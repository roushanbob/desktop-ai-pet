"""Desktop AI Pet companion with local memory, adaptive language, accurate clock, and online-aware proactive voice reminders."""
import sys
from dataclasses import replace
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from src.brain_db import BrainDB
from src.config import load_settings, save_settings, get_resource_path, LANGUAGE_OPTIONS
from src.pet_window import PetWindow
from src.chat_popup import ChatPopup
from src.gemini_live import GeminiTextClient, GeminiLiveManager
from src.memory_engine import MemoryEngine
from src.network_monitor import NetworkMonitor
from src.proactive_speaker import ProactiveSpeaker
from src.reminder_engine import ReminderEngine
from src.tools_registry import ToolExecutor
from src.voice_fallback import FallbackVoiceManager
from src import skins, companion
from src.privacy_ui import request_image


class SettingsDialog(QDialog):
    mic_test = Signal(bool)

    def __init__(self, settings, brain_db=None, tool_executor=None):
        super().__init__()
        self.settings = settings
        self._db = brain_db
        self._tools = tool_executor
        self.setWindowTitle('Pet settings')
        self.resize(650, 760)
        outer = QVBoxLayout(self)
        tabs = QTabWidget()
        outer.addWidget(tabs)

        # Tab 1: General / Voice
        general = QWidget()
        layout = QFormLayout(general)
        tabs.addTab(general, 'General / Voice')
        self.name = QLineEdit(settings.pet_name)
        self.key = QLineEdit(settings.api_key)
        self.key.setEchoMode(QLineEdit.Password)
        self.language = QComboBox()
        self.language.addItems(LANGUAGE_OPTIONS)
        self.language.setCurrentText(settings.language)
        self.skin = QComboBox()
        self.skin.addItems(skins.options())
        self.skin.setCurrentText(settings.skin)
        self.style = QComboBox()
        self.style.addItems(list(companion.STYLES))
        self.style.setCurrentText(settings.personality)
        self.size = QSpinBox()
        self.size.setRange(100, 220)
        self.size.setValue(settings.pet_size)
        for label, widget in [
            ('Name', self.name),
            ('Gemini API key', self.key),
            ('Language', self.language),
            ('Skin', self.skin),
            ('Personality', self.style),
            ('Size', self.size),
        ]:
            layout.addRow(label, widget)
        from src.settings_controls import ShortcutButton
        from src.audio_panel import AudioPanel
        self.shortcut = ShortcutButton(settings.shortcut_toggle_voice)
        layout.addRow('Mic ON / OFF shortcut', self.shortcut)
        self.one_turn = QCheckBox('Ek jawab ke baad mic OFF')
        self.one_turn.setChecked(settings.voice_one_turn)
        layout.addRow(self.one_turn)
        self.barge = QCheckBox('Bolkar interrupt karein (headphones ke liye)')
        self.barge.setChecked(settings.barge_in_enabled)
        layout.addRow(self.barge)
        self.fallback = QCheckBox('Fallback voice use karein')
        self.fallback.setChecked(settings.prefer_fallback_voice)
        layout.addRow(self.fallback)
        self.quick_controls = QCheckBox('Quick Controls ON (Wi-Fi, Bluetooth, Brightness, Volume, YouTube)')
        self.quick_controls.setChecked(getattr(settings, 'quick_controls_enabled', True))
        layout.addRow(self.quick_controls)
        self.pause = QSpinBox()
        self.pause.setRange(400, 1500)
        self.pause.setSingleStep(50)
        self.pause.setSuffix(' ms')
        self.pause.setValue(settings.voice_pause_ms)
        layout.addRow('Bolne ke baad wait', self.pause)
        self._mic_allowed = not settings.privacy_locked
        self._mic_btn = QPushButton(self)
        self._mic_btn.hide()

        # Tab 2: Mic / Audio Quality
        self.audio = AudioPanel(self, settings)
        tabs.addTab(self.audio, 'Mic / Audio Quality')

        # Tab 3: Memory & Profile
        mem_tab = QWidget()
        mem_layout = QVBoxLayout(mem_tab)
        tabs.addTab(mem_tab, 'Memory & Profile')
        self.auto_memory = QCheckBox('Local AI Memory ON (app me sab yaad rakhe)')
        self.auto_memory.setChecked(bool(getattr(settings, 'auto_memory_enabled', True) or settings.memory_enabled))
        mem_layout.addWidget(self.auto_memory)
        add_mem_row = QHBoxLayout()
        self.mem_input = QLineEdit()
        self.mem_input.setPlaceholderText('e.g. Name = Roushan ya Mujhe Python pasand hai')
        add_mem_btn = QPushButton('Add')
        add_mem_btn.clicked.connect(self._add_memory_item)
        add_mem_row.addWidget(self.mem_input)
        add_mem_row.addWidget(add_mem_btn)
        mem_layout.addLayout(add_mem_row)
        self.mem_list = QListWidget()
        mem_layout.addWidget(self.mem_list)
        mem_actions = QHBoxLayout()
        del_mem_btn = QPushButton('Delete Selected')
        del_mem_btn.clicked.connect(self._delete_selected_memory)
        ref_mem_btn = QPushButton('Refresh')
        ref_mem_btn.clicked.connect(self._refresh_memory_list)
        mem_actions.addWidget(del_mem_btn)
        mem_actions.addWidget(ref_mem_btn)
        mem_layout.addLayout(mem_actions)
        self.mem_status = QLabel('')
        mem_layout.addWidget(self.mem_status)

        # Tab 4: Reminders
        rem_tab = QWidget()
        rem_layout = QVBoxLayout(rem_tab)
        tabs.addTab(rem_tab, 'Reminders')
        self.dnd_check = QCheckBox('Do Not Disturb (voice reminders pause karein)')
        self.dnd_check.setChecked(bool(settings.dnd))
        rem_layout.addWidget(self.dnd_check)
        add_rem_row = QHBoxLayout()
        self.rem_title_in = QLineEdit()
        self.rem_title_in.setPlaceholderText('Reminder title (e.g. Gym jaana hai)')
        self.rem_time_in = QLineEdit()
        self.rem_time_in.setPlaceholderText('Time (e.g. 10 minute baad / kal subah 9 baje)')
        self.rem_rec_in = QComboBox()
        self.rem_rec_in.addItems(['none', 'daily', 'weekly', 'weekdays'])
        add_rem_btn = QPushButton('Add')
        add_rem_btn.clicked.connect(self._add_reminder_item)
        add_rem_row.addWidget(self.rem_title_in, 2)
        add_rem_row.addWidget(self.rem_time_in, 2)
        add_rem_row.addWidget(self.rem_rec_in, 1)
        add_rem_row.addWidget(add_rem_btn)
        rem_layout.addLayout(add_rem_row)
        self.rem_list = QListWidget()
        rem_layout.addWidget(self.rem_list)
        rem_actions = QHBoxLayout()
        cancel_rem_btn = QPushButton('Cancel Selected')
        cancel_rem_btn.clicked.connect(self._cancel_selected_reminder)
        ref_rem_btn = QPushButton('Refresh')
        ref_rem_btn.clicked.connect(self._refresh_reminder_list)
        rem_actions.addWidget(cancel_rem_btn)
        rem_actions.addWidget(ref_rem_btn)
        rem_layout.addLayout(rem_actions)
        self.rem_status = QLabel('Online hone par pet khud API voice se bolega; offline hone par chup rahega aur wapas online aane par sorry bolkar yaad dilayega.')
        self.rem_status.setWordWrap(True)
        rem_layout.addWidget(self.rem_status)

        note = QLabel('Startup par mic OFF. Shortcut ya pet par left-click se ON/OFF. Wake word nahi hai. Speaker echo ke liye interrupt option OFF rakhein.')
        note.setWordWrap(True)
        layout.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.mic_test.connect(lambda active: buttons.button(QDialogButtonBox.Save).setEnabled(not active))
        self._refresh_memory_list()
        self._refresh_reminder_list()

    def _label(self, text, name):
        label = QLabel(text)
        label.setObjectName(name)
        return label

    def _refresh_memory_list(self):
        self.mem_list.clear()
        if self._db is None:
            return
        for k, v in self._db.get_profile().items():
            item = QListWidgetItem(f"[Profile] {k} = {v}")
            item.setData(256, ('profile', k))
            self.mem_list.addItem(item)
        for m in self._db.list_memories(limit=100):
            item = QListWidgetItem(f"[#{m.id} | {m.category}] {m.content}")
            item.setData(256, ('memory', m.id))
            self.mem_list.addItem(item)

    def _add_memory_item(self):
        if self._db is None:
            return
        raw = self.mem_input.text().strip()
        if not raw:
            return
        try:
            k, sep, v = raw.partition('=')
            if sep and k.strip() and v.strip():
                self._db.set_profile_fact(k.strip(), v.strip(), confidence=1.0, source='settings_ui')
            else:
                self._db.add_memory(raw, category='explicit', importance=5)
            self.mem_input.clear()
            self.mem_status.setText('Saved!')
            self._refresh_memory_list()
        except ValueError as exc:
            self.mem_status.setText(str(exc))

    def _delete_selected_memory(self):
        if self._db is None:
            return
        item = self.mem_list.currentItem()
        if item is None:
            return
        payload = item.data(256)
        if not payload:
            return
        kind, ident = payload
        if kind == 'profile':
            self._db.delete_profile_fact(str(ident))
        else:
            self._db.delete_memory(int(ident))
        self._refresh_memory_list()

    def _refresh_reminder_list(self):
        self.rem_list.clear()
        if self._db is None:
            return
        for r in self._db.list_reminders(statuses=['pending', 'missed_offline', 'speaking'], limit=50):
            rec_tag = f" ({r.recurrence})" if r.recurrence != 'none' else ''
            item = QListWidgetItem(f"[#{r.id}] {r.title} — {r.due_at_local} [{r.status}]{rec_tag}")
            item.setData(256, r.id)
            self.rem_list.addItem(item)

    def _add_reminder_item(self):
        if self._tools is None:
            return
        title = self.rem_title_in.text().strip()
        when = self.rem_time_in.text().strip()
        rec = self.rem_rec_in.currentText()
        res = self._tools.execute('set_reminder', {'title': title, 'time_expression': when, 'recurrence': rec})
        if res.get('ok'):
            self.rem_title_in.clear()
            self.rem_time_in.clear()
            self.rem_status.setText(f"Reminder set: {res.get('title')} ({res.get('spoken_time')})")
            self._refresh_reminder_list()
        else:
            self.rem_status.setText(str(res.get('error', 'Failed to add reminder.')))

    def _cancel_selected_reminder(self):
        if self._db is None:
            return
        item = self.rem_list.currentItem()
        if item is None:
            return
        rid = item.data(256)
        if rid is not None:
            self._db.cancel_reminder(int(rid))
            self._refresh_reminder_list()

    def build_updated_settings(self):
        return replace(
            self.settings,
            pet_name=self.name.text().strip() or 'Chotu',
            api_key=self.key.text().strip(),
            language=self.language.currentText(),
            skin=self.skin.currentText(),
            personality=self.style.currentText(),
            pet_size=self.size.value(),
            setup_completed=True,
            shortcut_toggle_voice=self.shortcut.value,
            voice_one_turn=self.one_turn.isChecked(),
            barge_in_enabled=self.barge.isChecked(),
            prefer_fallback_voice=self.fallback.isChecked(),
            voice_pause_ms=self.pause.value(),
            voice_controls_version=2,
            auto_memory_enabled=self.auto_memory.isChecked(),
            memory_enabled=self.auto_memory.isChecked(),
            quick_controls_enabled=self.quick_controls.isChecked(),
            dnd=self.dnd_check.isChecked(),
            **self.audio.values(),
        )


class Bridge(QObject):
    chunk = Signal(str)
    done = Signal(str)
    error = Signal(str)


class DesktopPetApp(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._settings = load_settings()
        self._locked = self._settings.privacy_locked
        self.busy = False
        self._voice_requested = False
        self._settings_open = False

        # Core local brain, memory, tools, network monitor, and proactive reminder engine
        self.brain_db = BrainDB()
        self.memory_engine = MemoryEngine(self.brain_db, self._settings)
        self.tool_executor = ToolExecutor(self.brain_db, memory_engine=self.memory_engine, settings=self._settings)

        self._pet = PetWindow(self._settings.pet_size, self._settings.sleep_timeout_seconds)
        self._pet.set_companion(self._settings.skin, companion.level(self._settings))
        self._chat = ChatPopup(self._settings.pet_name, False)

        self.text = GeminiTextClient(self._settings, memory_engine=self.memory_engine, tool_executor=self.tool_executor)
        self.live = GeminiLiveManager(self._settings, memory_engine=self.memory_engine, tool_executor=self.tool_executor)
        self.fallback = FallbackVoiceManager(self._settings, memory_engine=self.memory_engine, tool_executor=self.tool_executor)

        self.network = NetworkMonitor()
        self.proactive_speaker = ProactiveSpeaker(
            self._settings,
            is_online_fn=lambda: self.network.is_online,
            live_manager=self.live,
            user_name_fn=lambda: self.brain_db.get_profile_fact("name") or "",
        )
        self.reminder_engine = ReminderEngine(
            self.brain_db,
            self.network,
            self.proactive_speaker,
            self._settings,
        )

        self.bridge = Bridge()
        self.bridge.chunk.connect(self._chat.append_assistant_chunk)
        self.bridge.done.connect(self.finished)
        self.bridge.error.connect(self.error)
        self._chat.send_text_requested.connect(self.send)
        self._chat.settings_requested.connect(self.open_settings)
        self._chat.voice_toggle_requested.connect(self.toggle_voice)
        self._chat.clear_history_requested.connect(self.text.clear_history)
        self._pet.left_clicked.connect(self.toggle_voice)
        self._pet.right_clicked.connect(self.toggle_chat)
        self._pet.hide_requested.connect(self._pet.hide)

        self.live.assistant_transcript.connect(self._chat.append_assistant_chunk)
        self.live.user_transcript.connect(self._chat.append_user_message)
        self.live.turn_finished.connect(self._chat.finish_assistant_stream)
        self.live.quota_exhausted.connect(self.start_fallback)
        self.fallback.assistant_reply.connect(self.reply)
        for voice in (self.live, self.fallback):
            voice.error_occurred.connect(self.error)
            voice.state_changed.connect(self.voice_state)
            voice.status_message.connect(self.voice_status)

        # Proactive reminder UI signals
        self.proactive_speaker.state_changed.connect(self._pet.set_core_state)
        self.proactive_speaker.status_message.connect(self.voice_status)
        self.reminder_engine.reminder_triggered.connect(self._on_reminder_triggered)

        self.menu = QMenu()
        for label, callback in [
            ('Chat', self.toggle_chat),
            ('Voice', self.toggle_voice),
            ('Show pet', self._pet.show),
            ('Settings', self.open_settings),
            ('Lock / unlock mic and screen', self.toggle_lock),
            ('Quit', self.shutdown),
        ]:
            self.menu.addAction(label, callback)
        self.tray = QSystemTrayIcon(QIcon(str(get_resource_path('assets/icon.ico'))), app)
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip('Desktop AI Pet')
        from src.hotkeys import GlobalHotkeys
        self.hotkeys = GlobalHotkeys(app)

    def start(self):
        self._pet.place_default_position(self._settings.pet_x, self._settings.pet_y)
        self._pet.show()
        self.tray.show()
        self.register_shortcuts()
        self.network.start()
        self.reminder_engine.start()
        self.voice_status('Mic OFF — shortcut ya pet par click karein')

    def _on_reminder_triggered(self, _rid: int, spoken_text: str, is_late: bool):
        prefix = 'Missed Reminder: ' if is_late else 'Reminder: '
        if spoken_text:
            self._pet.show_bubble((prefix + spoken_text)[:120])
            self._chat.append_system_note(prefix + spoken_text)

    def register_shortcuts(self):
        errors = self.hotkeys.register([
            (self._settings.shortcut_toggle_voice, self.toggle_voice),
            (self._settings.shortcut_toggle_pet, self.toggle_pet),
            (self._settings.shortcut_privacy_lock, self.toggle_lock),
        ])
        for error in errors:
            self._chat.append_system_note(error)
        if errors:
            self._pet.show_bubble(errors[0])

    def toggle_pet(self):
        if self._pet.isVisible():
            self._pet.hide()
        else:
            self._pet.show()

    def toggle_chat(self):
        if self._chat.isVisible():
            self._chat.hide()
        else:
            self._chat.anchor_next_to(self._pet.geometry())
            self._chat.show()

    def open_settings(self):
        if self._settings_open:
            return
        self._settings_open = True
        self.hotkeys.clear()
        self._voice_requested = False
        self.live.stop_session(wait=True)
        self.fallback.stop()
        dialog = SettingsDialog(self._settings, brain_db=self.brain_db, tool_executor=self.tool_executor)
        dialog._mic_allowed = not self._locked and not self.live.is_active() and not self.fallback.is_active()
        if dialog.exec():
            self.live.stop_session()
            self.fallback.stop()
            self._settings = dialog.build_updated_settings()
            save_settings(self._settings)
            self.memory_engine.update_settings(self._settings)
            self.tool_executor.update_settings(self._settings)
            self.reminder_engine.update_settings(self._settings)
            for client in (self.text, self.live, self.fallback):
                client.update_settings(self._settings)
            self._pet.set_pet_size(self._settings.pet_size)
            self._pet.set_companion(self._settings.skin, companion.level(self._settings))
            self._chat.set_pet_name(self._settings.pet_name)
        self._settings_open = False
        self.register_shortcuts()

    def send(self, prompt, include_screen=False):
        if self.busy:
            return
        # Handle local /remember, yaad rakho, /memory, /forget commands directly
        mem_reply = self.memory_engine.handle_command(prompt)
        if mem_reply:
            self.reply(mem_reply)
            return
        from src.capabilities import local_answer
        answer = local_answer(prompt, self._settings, get_resource_path('assets/features'))
        if answer:
            self.reply(answer)
            return
        if not self._settings.effective_api_key():
            self._chat.append_system_note('Set your Gemini API key in Settings.')
            return
        capture = None
        if include_screen:
            if self._locked:
                return
            capture = request_image(self)
            if capture is None:
                return
        self.busy = True
        self._chat.set_busy(True)
        self._chat.begin_assistant_stream()
        self._pet.set_core_state('thinking')
        self.text.stream_reply(
            prompt=prompt,
            capture=capture,
            on_chunk=self.bridge.chunk.emit,
            on_done=self.bridge.done.emit,
            on_error=self.bridge.error.emit,
        )

    def reply(self, text):
        self._chat.begin_assistant_stream()
        self._chat.append_assistant_chunk(text)
        self.finished()

    def finished(self, text=''):
        self.busy = False
        self._chat.set_busy(False)
        self._chat.finish_assistant_stream()
        self._pet.set_core_state('idle')

    def error(self, message):
        self.finished()
        self._chat.append_system_note(message)

    def voice_state(self, state):
        self._pet.set_core_state(state)
        self._chat.set_voice_active(state in ('listening', 'thinking', 'speaking'))
        if state == 'idle':
            self._voice_requested = False
            self.voice_status('Mic OFF — shortcut ya pet par click karein')
        elif state == 'listening':
            self.voice_status('Mic ON — boliye...')

    def voice_status(self, message):
        self._pet.show_bubble(message)
        self.tray.setToolTip(('Desktop AI Pet | ' + message)[:127])

    def toggle_voice(self):
        if self._settings_open:
            return
        if self.live.is_active() or self.fallback.is_active():
            self._voice_requested = False
            self.live.stop_session()
            self.fallback.stop()
            self.voice_status('Mic band ho raha hai...')
            return
        if self._locked:
            self.voice_status('Mic locked — Ctrl+Shift+P se unlock karein')
            return
        if not self._settings.effective_api_key():
            self.open_settings()
            return
        self._voice_requested = True
        self._pet.show()
        self.voice_status('Voice connect ho rahi hai...')
        if self._settings.prefer_fallback_voice:
            self.start_fallback()
        else:
            self.live.start_session()

    def start_fallback(self, *args):
        self.live.stop_session()
        if self._voice_requested and not self._locked and not self._settings_open:
            self.fallback.start_turn()

    def toggle_lock(self):
        self._locked = not self._locked
        self._settings.privacy_locked = self._locked
        if self._locked:
            self._voice_requested = False
            self.live.stop_session()
            self.fallback.stop()
            self.text.cancel_images()
        self.tool_executor.update_settings(self._settings)
        save_settings(self._settings)
        self._pet.show_bubble('Privacy locked' if self._locked else 'Privacy unlocked')

    def shutdown(self):
        self._voice_requested = False
        self.hotkeys.close()
        self.reminder_engine.stop()
        self.network.stop()
        self.live.stop_session()
        self.fallback.stop()
        self._settings.pet_x, self._settings.pet_y = self._pet.x(), self._pet.y()
        save_settings(self._settings)
        self.brain_db.close()
        self.tray.hide()
        self._pet.close()
        self._chat.close()
        self.app.quit()


def main():
    if '--remove-local-data' in sys.argv:
        from src.cleanup import cleanup
        cleanup()
        return 0
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    owner = DesktopPetApp(app)
    owner.start()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
