"""Desktop AI Pet companion with local memory, adaptive language, accurate clock, and online-aware proactive voice reminders."""
import os
import sys
import time
from dataclasses import replace
from PySide6.QtCore import QObject, Qt, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QScrollArea,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from src import __version__, __app_name__
from src.brain_db import BrainDB
from src.config import load_settings, save_settings, get_resource_path, LANGUAGE_OPTIONS, set_windows_autostart
from src.pet_window import PetWindow
from src.chat_popup import ChatPopup
from src.gemini_live import GeminiTextClient, GeminiLiveManager
from src.memory_engine import MemoryEngine
from src.ghost_mode import GhostModeMonitor
from src.settings_controls import DropDown
from src.network_monitor import NetworkMonitor
from src.privacy import DEFAULT_BLOCK, Denied, MODES
from src.proactive_speaker import ProactiveSpeaker
from src.reminder_engine import ReminderEngine
from src.tools_registry import ToolExecutor
from src.ui_theme import APP_DIALOG_QSS, bring_window_to_front
from src.underline_monitor import DirectDrawOverlay, DirectUnderlineMonitor, UNDERLINE_TRIGGER_OPTIONS
from src import skins, companion


class SettingsDialog(QDialog):
    api_test_result = Signal(str)

    def __init__(self, settings, brain_db=None, tool_executor=None):
        super().__init__()
        self.settings = settings
        self._db = brain_db
        self._tools = tool_executor
        self.rerun_setup_requested = False
        self.quit_app_requested = False
        self.setWindowTitle(f'Desktop AI Pet v{__version__} — Settings')
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        screen = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(640,screen.width()-20), min(560,screen.height()-48))
        self.resize(min(780,screen.width()-20), min(780,screen.height()-48))
        self.setStyleSheet(APP_DIALOG_QSS)
        icon_path = get_resource_path('assets/icon.ico')
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Unified dark header matching ChatPopup & OnboardingWizard
        header = QWidget(self)
        header.setObjectName('DialogHeader')
        h_lay = QVBoxLayout(header)
        h_lay.setContentsMargins(22, 16, 22, 14)
        h_lay.setSpacing(3)
        h_title = QLabel('Desktop AI Pet Settings', header)
        h_title.setObjectName('DialogTitle')
        h_sub = QLabel('Configure your companion, Gemini API key, audio quality, local memory, and proactive reminders.', header)
        h_sub.setObjectName('DialogSubtitle')
        h_sub.setWordWrap(True)
        h_lay.addWidget(h_title)
        h_lay.addWidget(h_sub)
        root.addWidget(header)

        outer = QVBoxLayout()
        outer.setContentsMargins(18, 14, 18, 16)
        outer.setSpacing(12)
        tabs = QTabWidget()
        outer.addWidget(tabs, 1)

        def scroll_tab(page, title):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(page)
            area.setFrameShape(QFrame.Shape.NoFrame)
            tabs.addTab(area, title)


        # Tab 1: General & Voice
        general = QWidget()
        layout = QFormLayout(general)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(10)
        scroll_tab(general, 'General && Voice')
        self.name = QLineEdit(settings.pet_name)
        self.name.setPlaceholderText('e.g., Nova, Chotu, Jarvis')
        self.key = QLineEdit(settings.api_key)
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText('Gemini API key • protected by your Windows account')
        self.language = DropDown()
        self.language.addItems(LANGUAGE_OPTIONS)
        self.language.setCurrentText(settings.language)
        self.language.setToolTip("Auto follows each question. Hindi uses Devanagari, Hinglish uses Roman letters. A fixed reply preference does not translate your transcript.")
        self.skin = DropDown()
        self.skin.addItems(skins.options())
        self.skin.setCurrentText(settings.skin)
        self.style = DropDown()
        self.style.addItems(list(companion.STYLES))
        self.style.setCurrentText(settings.personality)
        self.pet_size_box = QSpinBox()
        self.pet_size_box.setRange(100, 220)
        self.pet_size_box.setSuffix(' px')
        self.pet_size_box.setValue(settings.pet_size)
        for label, widget in [
            ('Pet Name', self.name),
            ('Gemini API Key', self.key),
            ('Reply Language', self.language),
            ('Skin', self.skin),
            ('Personality', self.style),
            ('Pet Size', self.pet_size_box),
        ]:
            layout.addRow(label, widget)
        from src.settings_controls import ShortcutButton
        from src.audio_panel import AudioPanel
        self.one_turn = QCheckBox('Turn mic off automatically after one reply')
        self.one_turn.setChecked(settings.voice_one_turn)
        layout.addRow(self.one_turn)
        self.barge = QCheckBox('Allow voice interrupt / barge-in (best with headphones)')
        self.barge.setChecked(settings.barge_in_enabled)
        layout.addRow(self.barge)
        self.quick_controls = QCheckBox('Enable 5 Quick Controls (Wi-Fi, Bluetooth, Brightness, Volume, YouTube)')
        self.quick_controls.setChecked(getattr(settings, 'quick_controls_enabled', True))
        layout.addRow(self.quick_controls)
        self.autostart = QCheckBox('Start automatically when Windows starts')
        self.autostart.setChecked(bool(getattr(settings, 'auto_start_windows', False)))
        behavior = QWidget()
        choices = QVBoxLayout(behavior)
        choices.setContentsMargins(18,18,18,18)
        choices.setSpacing(14)
        self.auto_ghost = QCheckBox('Hide the pet while another app is full screen')
        self.auto_ghost.setChecked(settings.auto_ghost_enabled)
        self.context_moods = QCheckBox('Change pet mood based on the foreground app')
        self.context_moods.setChecked(settings.context_moods_enabled)
        for item in (self.auto_ghost, self.context_moods, self.autostart):
            choices.addWidget(item)
        hint = QLabel('Activity detection checks the active window locally. Move the pet to save its position.')
        hint.setObjectName('HintText')
        hint.setWordWrap(True)
        choices.addWidget(hint)
        from src.config import PERFORMANCE_MODES
        title = QLabel("Performance")
        title.setObjectName("SectionTitle")
        choices.addWidget(title)
        self.performance_mode = DropDown()
        self.performance_mode.addItems(PERFORMANCE_MODES)
        self.performance_mode.setCurrentText(settings.performance_mode)
        choices.addWidget(self.performance_mode)
        self.mode_help = QLabel()
        self.mode_help.setObjectName("HintText")
        self.mode_help.setWordWrap(True)
        choices.addWidget(self.mode_help)
        self.keep_voice_ready = QCheckBox("Keep voice ready for a faster first reply")
        self.keep_voice_ready.setChecked(settings.keep_voice_ready)
        choices.addWidget(self.keep_voice_ready)

        def explain_mode(mode):
            self.keep_voice_ready.setEnabled(mode == "Balanced")
            self.auto_ghost.setEnabled(mode != "Gaming")
            self.mode_help.setText({
                "Balanced": "Normal motion. Voice loads on first use. Keeping it ready uses more memory.",
                "Gaming": "Always hide in fullscreen and reduce animation. Voice loads on demand.",
                "Battery Saver": "Slower animations and fewer background checks. Voice loads on demand.",
            }.get(mode, ""))
        self.performance_mode.currentTextChanged.connect(explain_mode)
        explain_mode(self.performance_mode.currentText())
        choices.addStretch(1)
        self.pause = QSpinBox()
        self.pause.setRange(250, 1500)
        self.pause.setSingleStep(50)
        self.pause.setSuffix(' ms')
        self.pause.setValue(settings.voice_pause_ms)
        self.pause.setToolTip("Silence timeout before pet replies (default 320 ms).")
        layout.addRow('End-of-Speech Pause', self.pause)

        # Tab 2: Mic & Audio Quality
        self.audio = AudioPanel(self, settings)
        tabs.addTab(self.audio, 'Mic && Audio')

        # Tab 3: Memory & Profile
        mem_tab = QWidget()
        mem_layout = QVBoxLayout(mem_tab)
        mem_layout.setContentsMargins(16, 16, 16, 14)
        mem_layout.setSpacing(10)
        tabs.addTab(mem_tab, 'Memory && Profile')
        self.auto_memory = QCheckBox('Save memory on this PC and use relevant context in Gemini')
        self.auto_memory.setChecked(bool(getattr(settings, 'auto_memory_enabled', True) or settings.memory_enabled))
        mem_layout.addWidget(self.auto_memory)
        add_mem_row = QHBoxLayout()
        self.mem_input = QLineEdit()
        self.mem_input.setPlaceholderText('e.g., Name = Alex or I prefer concise technical explanations')
        add_mem_btn = QPushButton('Add Fact')
        add_mem_btn.setObjectName('PrimaryBtn')
        add_mem_btn.clicked.connect(self._add_memory_item)
        add_mem_row.addWidget(self.mem_input)
        add_mem_row.addWidget(add_mem_btn)
        mem_layout.addLayout(add_mem_row)
        self.mem_list = QListWidget()
        mem_layout.addWidget(self.mem_list)
        mem_actions = QHBoxLayout()
        del_mem_btn = QPushButton('Delete Selected')
        del_mem_btn.setObjectName('DangerBtn')
        del_mem_btn.clicked.connect(self._delete_selected_memory)
        ref_mem_btn = QPushButton('Refresh')
        ref_mem_btn.clicked.connect(self._refresh_memory_list)
        mem_actions.addWidget(del_mem_btn)
        mem_actions.addWidget(ref_mem_btn)
        mem_actions.addStretch(1)
        mem_layout.addLayout(mem_actions)
        self.mem_status = QLabel('')
        self.mem_status.setObjectName('HintText')
        mem_layout.addWidget(self.mem_status)

        # Tab 4: Reminders
        rem_tab = QWidget()
        rem_layout = QVBoxLayout(rem_tab)
        rem_layout.setContentsMargins(16, 16, 16, 14)
        rem_layout.setSpacing(10)
        tabs.addTab(rem_tab, 'Reminders')
        self.dnd_check = QCheckBox('Do Not Disturb (pause proactive voice reminders)')
        self.dnd_check.setChecked(bool(settings.dnd))
        rem_layout.addWidget(self.dnd_check)
        add_rem_row = QHBoxLayout()
        self.rem_title_in = QLineEdit()
        self.rem_title_in.setPlaceholderText('Reminder title (e.g., Team standup)')
        self.rem_time_in = QLineEdit()
        self.rem_time_in.setPlaceholderText('Time (e.g., in 10 minutes / tomorrow 9 AM)')
        self.rem_rec_in = DropDown()
        self.rem_rec_in.setMinimumContentsLength(10)
        self.rem_rec_in.addItems(['none', 'daily', 'weekly', 'weekdays'])
        add_rem_btn = QPushButton('Add')
        add_rem_btn.setObjectName('PrimaryBtn')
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
        cancel_rem_btn.setObjectName('DangerBtn')
        cancel_rem_btn.clicked.connect(self._cancel_selected_reminder)
        ref_rem_btn = QPushButton('Refresh')
        ref_rem_btn.clicked.connect(self._refresh_reminder_list)
        rem_actions.addWidget(cancel_rem_btn)
        rem_actions.addWidget(ref_rem_btn)
        rem_actions.addStretch(1)
        rem_layout.addLayout(rem_actions)
        self.rem_status = QLabel('When online, your pet speaks reminders via API voice. While offline it stays silent, then apologizes and delivers missed reminders once reconnected.')
        self.rem_status.setObjectName('HintText')
        self.rem_status.setWordWrap(True)
        rem_layout.addWidget(self.rem_status)

        # Tab: Screen Privacy
        priv_tab = QWidget()
        priv_layout = QVBoxLayout(priv_tab)
        priv_layout.setContentsMargins(16, 16, 16, 14)
        priv_layout.setSpacing(10)
        tabs.addTab(priv_tab, 'Privacy')
        self.share_mode = DropDown()
        self.share_mode.addItems(MODES)
        self.share_mode.setCurrentText(settings.screen_mode)
        priv_layout.addWidget(QLabel("Chat preview scope • Privacy Mode blocks all screen sharing"))
        priv_layout.addWidget(self.share_mode)
        self.review_share = QCheckBox('Preview the screen before sending it with a chat message')
        self.review_share.setChecked(settings.review_before_sharing)
        def constrain_scope(mode):
            forced = mode not in ("Balanced", "Full Screen")
            self.review_share.setEnabled(not forced)
            if forced:
                self.review_share.setChecked(True)
        self.share_mode.currentTextChanged.connect(constrain_scope)
        constrain_scope(self.share_mode.currentText())
        self.review_share.setToolTip('Live Screen Vision requires separate confirmation and streams without per-frame previews.')
        self.review_gesture = QCheckBox('Preview highlights and share only the edited image')
        self.review_gesture.setChecked(settings.review_highlights)
        self.review_gesture.setToolTip('When off, highlights send a full display and close-up immediately.')
        priv_layout.addWidget(self.review_gesture)
        priv_layout.addWidget(self.review_share)
        self.redact = QCheckBox('In the preview, hide lines that look like passwords, card numbers or emails')
        self.redact.setChecked(settings.auto_redact)
        priv_layout.addWidget(self.redact)
        block_hint = QLabel('Blocked apps, one name per line. The screen is never sent while one of these is visible on it. Private browser windows are always blocked.')
        block_hint.setObjectName('HintText')
        block_hint.setWordWrap(True)
        priv_layout.addWidget(block_hint)
        self.blocked = QPlainTextEdit(settings.blocked_apps)
        priv_layout.addWidget(self.blocked, 1)
        reset_block = QPushButton('Restore Default List')
        reset_block.clicked.connect(lambda: self.blocked.setPlainText(DEFAULT_BLOCK))
        priv_layout.addWidget(reset_block)

        # Tab 5: Shortcuts & Underline Gesture
        sc_tab = QWidget()
        sc_layout = QVBoxLayout(sc_tab)
        sc_layout.setContentsMargins(16, 16, 16, 14)
        sc_layout.setSpacing(12)
        scroll_tab(sc_tab, 'Shortcuts')

        kb_card = QFrame(sc_tab)
        kb_card.setObjectName('CardPanel')
        kb_lay = QVBoxLayout(kb_card)
        kb_lay.setContentsMargins(16, 14, 16, 14)
        kb_lay.setSpacing(10)
        kb_title = QLabel('Global Keyboard Shortcuts', kb_card)
        kb_title.setObjectName('SectionTitle')
        kb_hint = QLabel('Click any shortcut button and press your preferred key combination (Ctrl, Alt, or Shift + key). Press Esc to cancel.', kb_card)
        kb_hint.setObjectName('HintText')
        kb_hint.setWordWrap(True)
        kb_lay.addWidget(kb_title)
        kb_lay.addWidget(kb_hint)

        sc_form = QFormLayout()
        sc_form.setSpacing(10)
        self.shortcut = ShortcutButton(settings.shortcut_toggle_voice)
        self.shortcut_pet = ShortcutButton(settings.shortcut_toggle_pet)
        self.shortcut_highlight = ShortcutButton(getattr(settings, 'shortcut_highlight', 'Ctrl+Shift+S'))
        self.shortcut_lock = ShortcutButton(settings.shortcut_privacy_lock)
        self._shortcut_buttons = [
            ('Mic ON / OFF', self.shortcut),
            ('Show / Hide Pet', self.shortcut_pet),
            ('Direct Screen Highlight', self.shortcut_highlight),
            ('Privacy Lock (Mic and Screen)', self.shortcut_lock),
        ]
        for lbl, btn in self._shortcut_buttons:
            btn.setMinimumWidth(180)
            btn.changed.connect(self._check_shortcut_conflicts)
            sc_form.addRow(lbl, btn)
        kb_lay.addLayout(sc_form)
        sc_layout.addWidget(kb_card)

        mouse_card = QFrame(sc_tab)
        mouse_card.setObjectName('CardPanel')
        m_lay = QVBoxLayout(mouse_card)
        m_lay.setContentsMargins(16, 14, 16, 14)
        m_lay.setSpacing(10)
        m_title = QLabel('Direct Screen Underline Gesture', mouse_card)
        m_title.setObjectName('SectionTitle')
        m_hint = QLabel('Hold the selected key and drag your mouse over any text or error on screen — review the highlighted image before sharing. You can change this in Privacy.', mouse_card)
        m_hint.setObjectName('HintText')
        m_hint.setWordWrap(True)
        m_form = QFormLayout()
        self.underline_trigger = DropDown()
        self.underline_trigger.addItems(UNDERLINE_TRIGGER_OPTIONS)
        self.underline_trigger.setCurrentText(getattr(settings, 'underline_drag_trigger', 'Shift + Drag'))
        m_form.addRow('Underline Trigger', self.underline_trigger)
        m_lay.addWidget(m_title)
        m_lay.addWidget(m_hint)
        m_lay.addLayout(m_form)
        self.followup = QCheckBox("Open mic after highlighting when voice is off")
        self.followup.setChecked(settings.highlight_followup_mic)
        self.followup.setToolTip("Off by default. Explain highlights by voice without opening the microphone.")
        m_lay.addWidget(self.followup)
        sc_layout.addWidget(mouse_card)

        sc_footer = QHBoxLayout()
        self.shortcut_status = QLabel('✓ All shortcuts are unique and ready', sc_tab)
        self.shortcut_status.setObjectName('StatusBadge')
        reset_sc_btn = QPushButton('Reset to Defaults', sc_tab)
        reset_sc_btn.clicked.connect(self._reset_shortcuts_defaults)
        sc_footer.addWidget(self.shortcut_status, 1)
        sc_footer.addWidget(reset_sc_btn)
        sc_layout.addLayout(sc_footer)
        sc_layout.addStretch(1)
        scroll_tab(behavior, 'Pet')
        from src.config import DEFAULT_LIVE_MODELS, DEFAULT_TEXT_MODELS, DEFAULT_VOICES
        api = QWidget()
        api_layout = QVBoxLayout(api)
        api_layout.setContentsMargins(18,18,18,18)
        api_form = QFormLayout()
        api_layout.addLayout(api_form)

        def model_box(label, items, current):
            box = DropDown()
            box.addItems(list(dict.fromkeys([*items, current])))
            box.setCurrentText(current)
            api_form.addRow(label, box)
            return box

        self.live_model = model_box("Live voice model", ["Auto", *DEFAULT_LIVE_MODELS], settings.live_model)
        self.text_model = model_box("Text model", ["Auto", *DEFAULT_TEXT_MODELS], settings.text_model)
        self.voice_name = model_box("Speaking voice", DEFAULT_VOICES, settings.voice_name)
        self.test_api = QPushButton("Test API")
        self.test_api.setObjectName("PrimaryBtn")
        self.test_api.clicked.connect(self._test_api)
        self.api_test_result.connect(self._show_api_test)
        self.api_report = QPlainTextEdit()
        self.api_report.setReadOnly(True)
        self.api_report.setPlaceholderText("Test results will appear here.")
        notice = QLabel("Enter a key under General & Voice. Auto tries available models. Test API uses Gemini quota "
                        "for sample text, a generated blue image and silence. No microphone, screen or chat history is used.")
        notice.setObjectName("HintText")
        notice.setWordWrap(True)
        api_layout.addWidget(notice)
        api_layout.addWidget(self.test_api)
        api_layout.addWidget(self.api_report, 1)
        tabs.addTab(api, 'Gemini')

        note = QLabel('Mic starts OFF on launch. Left-click the pet or press your shortcut to toggle voice. In Headphones mode full duplex sends mic audio during replies. Speakers use echo protection.')
        note.setObjectName('HintText')
        note.setWordWrap(True)
        layout.addRow(note)

        footer = QHBoxLayout()
        self._setup_btn = QPushButton('Run Setup Wizard')
        self._setup_btn.clicked.connect(self._request_rerun_setup)
        footer.addWidget(self._setup_btn)
        self._quit_btn = QPushButton('Quit App')
        self._quit_btn.setObjectName('DangerBtn')
        self._quit_btn.clicked.connect(self._request_quit_app)
        footer.addWidget(self._quit_btn)
        footer.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self._save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        if self._save_btn is not None:
            self._save_btn.setObjectName('PrimaryBtn')
            self._save_btn.setText('Save Changes')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        outer.addLayout(footer)
        root.addLayout(outer, 1)
        self._shortcut_conflict = False
        self._check_shortcut_conflicts()
        self._refresh_memory_list()
        self._refresh_reminder_list()

    def _show_api_test(self, result):
        self.api_report.setPlainText(result)
        self.test_api.setEnabled(True)

    def _test_api(self):
        import threading
        from src import compat
        from src.config import AppSettings
        sample = AppSettings(api_key=self.key.text().strip(), live_model=self.live_model.currentText(),
                             text_model=self.text_model.currentText(), voice_name=self.voice_name.currentText(),
                             auto_memory_enabled=False, quick_controls_enabled=False)
        if not sample.effective_api_key():
            self.api_report.setPlainText("Add your Gemini API key under General & Voice first.")
            return
        self.test_api.setEnabled(False)
        self.api_report.setPlainText("Testing Gemini with sample data…")
        def worker():
            try:
                _, result = compat.diagnose(sample)
            except Exception as exc:
                result = compat.explain(exc)
            try:
                self.api_test_result.emit(result)
            except RuntimeError:
                pass  # Settings was closed.
        threading.Thread(target=worker, name="GeminiDiagnostics", daemon=True).start()

    def _sync_save_enabled(self):
        if self._save_btn is not None:
            self._save_btn.setEnabled(not self._shortcut_conflict)

    def _check_shortcut_conflicts(self, *_):
        seen = {}
        dups = []
        for lbl, btn in self._shortcut_buttons:
            val = (btn.value or '').strip().upper()
            if not val:
                continue
            if val in seen:
                dups.append(f"{btn.value} ({seen[val]} & {lbl})")
            else:
                seen[val] = lbl
        self._shortcut_conflict = bool(dups)
        if dups:
            self.shortcut_status.setText('⚠ Conflict: ' + '; '.join(dups))
            self.shortcut_status.setStyleSheet(
                'color: #FCA5A5; background-color: #2A161B; border: 1px solid #7F1D1D; '
                'border-radius: 8px; padding: 5px 10px; font-size: 11px; font-weight: 600;'
            )
        else:
            self.shortcut_status.setText('✓ All shortcuts are unique and ready')
            self.shortcut_status.setStyleSheet(
                'color: #6EE7B7; background-color: #122620; border: 1px solid #065F46; '
                'border-radius: 8px; padding: 5px 10px; font-size: 11px; font-weight: 600;'
            )
        self._sync_save_enabled()

    def _reset_shortcuts_defaults(self):
        self.shortcut.setShortcutValue('Ctrl+Shift+V')
        self.shortcut_pet.setShortcutValue('Ctrl+Shift+H')
        self.shortcut_highlight.setShortcutValue('Ctrl+Shift+S')
        self.shortcut_lock.setShortcutValue('Ctrl+Shift+P')
        self.underline_trigger.setCurrentText('Shift + Drag')
        self._check_shortcut_conflicts()

    def _request_rerun_setup(self):
        self.rerun_setup_requested = True
        self.reject()

    def _request_quit_app(self):
        self.quit_app_requested = True
        self.reject()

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
            live_model=self.live_model.currentText(),
            text_model=self.text_model.currentText(),
            voice_name=self.voice_name.currentText(),
            language=self.language.currentText(),
            skin=self.skin.currentText(),
            personality=self.style.currentText(),
            pet_size=self.pet_size_box.value(),
            setup_completed=True,
            shortcut_toggle_voice=self.shortcut.value,
            shortcut_toggle_pet=self.shortcut_pet.value,
            shortcut_highlight=self.shortcut_highlight.value,
            shortcut_privacy_lock=self.shortcut_lock.value,
            underline_drag_trigger=self.underline_trigger.currentText(),
            highlight_followup_mic=self.followup.isChecked(),
            voice_one_turn=self.one_turn.isChecked(),
            barge_in_enabled=self.barge.isChecked(),
            auto_voice_data=False,
            prefer_fallback_voice=False,
            voice_pause_ms=self.pause.value(),
            auto_memory_enabled=self.auto_memory.isChecked(),
            memory_enabled=self.auto_memory.isChecked(),
            quick_controls_enabled=self.quick_controls.isChecked(),
            auto_start_windows=self.autostart.isChecked(),
            dnd=self.dnd_check.isChecked(),
            screen_mode=self.share_mode.currentText(),
            review_before_sharing=self.review_share.isChecked(),
            review_highlights=self.review_gesture.isChecked(),
            performance_mode=self.performance_mode.currentText(),
            keep_voice_ready=self.keep_voice_ready.isChecked(),
            auto_ghost_enabled=self.auto_ghost.isChecked(),
            context_moods_enabled=self.context_moods.isChecked(),
            auto_redact=self.redact.isChecked(),
            blocked_apps=self.blocked.toPlainText(),
            **self.audio.values(),
        )


class Bridge(QObject):
    text_event = Signal(int, str, str)
    action_fx = Signal(str)


class DesktopPetApp(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._settings = load_settings()
        self._settings.auto_voice_data = False
        self._settings.prefer_fallback_voice = False
        self._locked = self._settings.privacy_locked
        self.busy = False
        self._voice_requested = False
        self._settings_open = False
        self._live_state = "idle"
        self._highlight_epoch = 0
        self._preview_open = False
        self._sticky_status_until = 0.0
        self._voice_error = ""

        # Core local brain, memory, tools, network monitor, and proactive reminder engine
        self.brain_db = BrainDB()
        self.memory_engine = MemoryEngine(self.brain_db, self._settings)
        self.tool_executor = ToolExecutor(self.brain_db, memory_engine=self.memory_engine, settings=self._settings)

        self._pet = PetWindow(self._settings.pet_size, self._settings.sleep_timeout_seconds)
        self._pet.set_companion(self._settings.skin, companion.level(self._settings))
        self._chat = ChatPopup(self._settings.pet_name, False)
        if getattr(self._settings, "_key_warning", ""):
            self._chat.append_system_note(self._settings._key_warning)

        self.text = GeminiTextClient(self._settings, memory_engine=self.memory_engine, tool_executor=self.tool_executor)
        self.live = GeminiLiveManager(self._settings, memory_engine=self.memory_engine, tool_executor=self.tool_executor)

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
        self._text_epoch = 0
        self.bridge.text_event.connect(self._handle_text_event)
        self.bridge.action_fx.connect(lambda fx: self._pet.play_action_fx(fx, 2600))
        self.tool_executor.on_executed = self._on_tool_executed
        self._chat.send_text_requested.connect(self.send)
        self._chat.settings_requested.connect(self.open_settings)
        self._chat.voice_toggle_requested.connect(self.toggle_voice)
        self._chat.clear_history_requested.connect(self.clear_chat)
        self._chat.highlight_requested.connect(self.trigger_direct_highlight)
        self._chat.screen_vision_toggled.connect(self._on_screen_vision_toggled)
        self._pet.left_clicked.connect(self.toggle_voice)
        self._pet.right_clicked.connect(self.toggle_chat)
        self._pet.hide_requested.connect(self._pet.hide)
        self._pet.position_changed.connect(self._save_pet_position)
        self.ghost_monitor = GhostModeMonitor(
            ignore_hwnd_provider=lambda: (int(self._pet.winId()), int(self._chat.winId())),
        )
        self.ghost_monitor.fullscreen_changed.connect(self._pet.set_ghost_mode)
        self.ghost_monitor.activity_mood_changed.connect(self._pet.set_activity_mood)

        self._chat.voice_language = self._settings.language
        self.live.assistant_transcript.connect(self._chat.append_voice_answer)
        self.live.user_transcript.connect(self._chat.append_voice_chunk)
        self.live.turn_finished.connect(self._chat.finish_voice_turn)
        self.live.error_occurred.connect(self.voice_error)
        self.live.mic_level.connect(self._chat.set_mic_level)
        self.live.state_changed.connect(self.voice_state)
        self.live.status_message.connect(self.voice_status)

        # Proactive reminder UI signals
        self.proactive_speaker.state_changed.connect(self._pet.set_core_state)
        self.proactive_speaker.status_message.connect(self.voice_status)
        self.reminder_engine.reminder_triggered.connect(self._on_reminder_triggered)

        self._launch_overlay = None
        self.underline_monitor = DirectUnderlineMonitor(
            trigger=getattr(self._settings, 'underline_drag_trigger', 'Shift + Drag'),
            sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
        )
        self.underline_monitor.bundle_ready.connect(self._review_highlight)
        self.direct_draw = DirectDrawOverlay(
            sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
        )
        self.direct_draw.bundle_ready.connect(self._review_highlight)
        self.underline_monitor.refused.connect(self.voice_status)
        self.direct_draw.refused.connect(self.voice_status)

        self._pet.visibility_changed.connect(self._tune_polling)
        self._configure_performance()
        self.menu = QMenu()
        for label, callback in [
            ('Chat', self.toggle_chat),
            ('Voice', self.toggle_voice),
            ('Highlight Screen', self.trigger_direct_highlight),
            ('Show Pet', self._pet.show),
            ('Settings', self.open_settings),
            ('Run Setup Wizard', lambda: self.run_onboarding(play_launch_anim=True)),
            ('Lock / Unlock Mic & Screen', self.toggle_lock),
            ('Quit', self.shutdown),
        ]:
            self.menu.addAction(label, callback)
        self.tray = QSystemTrayIcon(QIcon(str(get_resource_path('assets/icon.ico'))), app)
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip(f'Desktop AI Pet v{__version__}')
        from src.hotkeys import GlobalHotkeys
        self.hotkeys = GlobalHotkeys(app)

    @staticmethod
    def _is_headless_test() -> bool:
        return bool(
            os.environ.get('PYTEST_CURRENT_TEST')
            or os.environ.get('QT_QPA_PLATFORM') == 'offscreen'
        )

    def _tune_polling(self, visible):
        mode = self._settings.performance_mode
        self.ghost_monitor.set_activity(mode, visible)
        self.underline_monitor.set_activity(mode, visible)

    def _configure_performance(self):
        settings = self._settings
        self._pet.set_performance_mode(settings.performance_mode)
        self.network.set_activity(settings.performance_mode)
        self.reminder_engine.set_activity(settings.performance_mode)
        self.ghost_monitor.configure(
            settings.auto_ghost_enabled or settings.performance_mode == "Gaming",
            settings.context_moods_enabled,
        )
        self._tune_polling(self._pet.isVisible())

    def _configure_voice_standby(self):
        if self._settings.keep_voice_ready and self._settings.performance_mode == "Balanced":
            self.live.preload()
        else:
            self.live.suspend_preload()

    def _save_pet_position(self, x, y):
        self._settings.pet_x, self._settings.pet_y = int(x), int(y)
        save_settings(self._settings)

    def _cancel_highlights(self):
        self._highlight_epoch += 1
        self.underline_monitor.cancel_pending()
        self.direct_draw.cancel_pending()

    def _handle_text_event(self, epoch, kind, text):
        if epoch != self._text_epoch:
            return
        if kind == "chunk":
            self._chat.append_assistant_chunk(text)
        elif kind == "done":
            self.finished(text)
        else:
            self.error(text)

    def clear_chat(self):
        self._text_epoch += 1
        self._cancel_highlights()
        self._chat.set_screen_vision(False)
        self.live.set_live_screen_enabled(False)
        self.live.clear_history()
        self.text.clear_history()
        if self.busy:
            self.finished()

    def _apply_settings(self, new_settings) -> None:
        self.live.stop_session()
        if (self._settings.effective_api_key() != new_settings.effective_api_key()
                or self._settings.live_model != new_settings.live_model):
            new_settings.last_live_model = ""
        self._settings = new_settings
        self.live.set_live_screen_enabled(False)
        self._chat.set_screen_vision(False)
        save_settings(self._settings)
        self._configure_performance()
        if getattr(new_settings, "_key_warning", ""):
            self._chat.append_system_note(new_settings._key_warning)
            self._pet.show_bubble(new_settings._key_warning, duration_ms=7000)
        if not self._is_headless_test():
            set_windows_autostart(bool(getattr(self._settings, 'auto_start_windows', False)))
        self.memory_engine.update_settings(self._settings)
        self.tool_executor.update_settings(self._settings)
        self.reminder_engine.update_settings(self._settings)
        self.underline_monitor.configure(
            trigger=getattr(self._settings, 'underline_drag_trigger', 'Shift + Drag'),
            sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
            locked=self._locked or self._settings.screen_mode == "Privacy Mode", blocked_apps=self._settings.blocked_apps,
        )
        for client in (self.text, self.live):
            client.update_settings(self._settings)
        if not self._is_headless_test():
            self._configure_voice_standby()
        self._pet.set_pet_size(self._settings.pet_size)
        self._pet.set_companion(self._settings.skin, companion.level(self._settings))
        self._chat.voice_language = self._settings.language
        self._chat.set_pet_name(self._settings.pet_name)

    def _finish_startup_reveal(self) -> None:
        self._pet.place_default_position(self._settings.pet_x, self._settings.pet_y)
        self._pet.show()
        self.tray.show()
        self.register_shortcuts()
        if not self._is_headless_test():
            self._configure_voice_standby()
            self.underline_monitor.configure(
                trigger=getattr(self._settings, 'underline_drag_trigger', 'Shift + Drag'),
                sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
                locked=self._locked or self._settings.screen_mode == "Privacy Mode", blocked_apps=self._settings.blocked_apps,
            )
            self.ghost_monitor.start()
            self.underline_monitor.start()
        # Reveal the pet and shortcuts first. Start the polling engines after
        # the UI has had a complete event-loop turn.
        QTimer.singleShot(180, self._start_background_services)
        if self.brain_db.recovered:
            self.brain_db.recovered = False
            self._chat.append_system_note(
                'Your local memory and reminders file was damaged, so a new one was started. '
                'The old file is kept as brain.damaged.db. Please set your reminders again.')
        self.voice_status(getattr(self._settings, '_key_warning', '') or 'Mic OFF — click pet or press shortcut')

    def _start_background_services(self) -> None:
        if getattr(self.app, "closingDown", lambda: False)():
            return
        self.network.start()
        self.reminder_engine.start()

    def _on_screen_vision_toggled(self, enabled: bool) -> None:
        if enabled and (self._locked or self._settings.screen_mode == 'Privacy Mode'):
            self._chat.set_screen_vision(False)
            self.live.set_live_screen_enabled(False)
            self.voice_status('Screen sharing blocked by Privacy Lock or Privacy Mode')
            return
        if enabled:
            approved = QMessageBox.question(
                self._chat, "Enable Screen Vision?",
                "During voice, Gemini will receive images of the entire display under the pointer "
                "without per-frame previews. Text messages may include a screenshot too. Continue?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if approved != QMessageBox.Yes or self._locked or self._settings_open:
                self._chat.set_screen_vision(False)
                self.live.set_live_screen_enabled(False)
                return
        self.live.set_live_screen_enabled(enabled)
        self.voice_status('Live Screen Vision: ON' if enabled else 'Live Screen Vision: OFF')

    def trigger_direct_highlight(self) -> None:
        if self._settings.screen_mode == "Privacy Mode":
            self.voice_status("Screen sharing is off in Privacy Mode")
            return
        if self._locked or self._settings_open:
            if self._locked:
                self.voice_status('Screen sharing blocked by Privacy Lock or Privacy Mode')
            return
        self._chat.hide()
        self.direct_draw.launch(sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
                                blocked_apps=self._settings.blocked_apps)

    def _on_tool_executed(self, name: str, result: dict) -> None:
        if not isinstance(result, dict):
            return
        if not result.get('ok'):
            self.bridge.action_fx.emit('error')
            return
        if name in ('control_volume', 'control_brightness', 'control_wifi', 'control_bluetooth', 'play_youtube'):
            self.bridge.action_fx.emit('control')
        elif name == 'save_user_fact':
            self.bridge.action_fx.emit('memory')
        elif name == 'set_reminder':
            self.bridge.action_fx.emit('reminder')

    def _review_highlight(self, bundle):
        if self._settings.screen_mode == "Privacy Mode":
            self.voice_status("Screen sharing is off in Privacy Mode")
            return
        if self._locked or self._settings_open or self._preview_open or bundle is None:
            return
        if not self._settings.effective_api_key() or not self._settings.review_highlights:
            self._on_direct_highlight(bundle)
            return
        from src.privacy_ui import review_highlight
        self._preview_open = True
        epoch = self._highlight_epoch
        try:
            edited = review_highlight(self, bundle)
        except Exception:
            self.voice_status("Preview unavailable. Nothing shared.")
            return
        finally:
            self._preview_open = False
        if edited is not None and epoch == self._highlight_epoch:
            self._on_direct_highlight(edited)

    def _on_direct_highlight(self, bundle) -> None:
        if self._locked or self._settings_open or self._settings.screen_mode == "Privacy Mode" or bundle is None:
            return
        self._pet.play_action_fx('highlight', 2600)
        prompt = (
            'Look closely at what I just underlined in glowing cyan on my screen '
            '(use the zoomed close-up image to read small text accurately). '
            'Explain or help with it clearly and concisely in 1-3 short spoken sentences, '
            'then stay ready for my follow-up voice question.'
        )
        if not self._settings.effective_api_key():
            self._pet.show_bubble('Set your Gemini API key in Settings first.')
            return

        if not bundle.crop_jpeg:
            prompt = ("Explain the reviewed image in 1-3 short spoken sentences, "
                      "then stay ready for my follow-up voice question.")
        self._pet.show()

        if self.live.is_active():
            self._pet.show_bubble('Explaining underlined area...')
            self.live.send_screen_bundle(bundle, prompt_hint=prompt)
            return

        self._voice_requested = self._settings.highlight_followup_mic
        self._voice_error = ""
        if not self._voice_requested:
            prompt = prompt.split(", then stay ready")[0] + "."
        self.voice_status("Connecting voice…" if self._voice_requested else "Explaining highlight • mic OFF")
        self.live.start_session(initial_bundle=bundle, initial_prompt=prompt,
                                output_only=not self._voice_requested)

    def _play_futuristic_launch(self, on_done) -> None:
        from src.launch_animation import FuturisticLaunchOverlay
        self._pet.hide()
        self._chat.hide()
        overlay = FuturisticLaunchOverlay(
            pet_name=self._settings.pet_name,
            skin=self._settings.skin,
            sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
        )
        self._launch_overlay = overlay
        overlay.finished.connect(on_done)
        overlay.start()

    def run_onboarding(self, play_launch_anim: bool = True) -> None:
        if self._settings_open:
            return
        from src.onboarding_wizard import OnboardingWizard
        self._settings_open = True
        self._cancel_highlights()
        self.hotkeys.clear()
        self._voice_requested = False
        self.live.stop_session(wait=True)
        self._chat.hide()
        wizard = OnboardingWizard(self._settings)
        accepted = wizard.open_in_front()
        if accepted:
            self._apply_settings(wizard.build_updated_settings())
        self._settings_open = False
        if accepted and play_launch_anim and not self._is_headless_test():
            self._play_futuristic_launch(self._finish_startup_reveal)
        else:
            self._finish_startup_reveal()

    def start(self):
        self._pet.place_default_position(self._settings.pet_x, self._settings.pet_y)
        self.tray.show()
        if not self._settings.setup_completed and not self._is_headless_test():
            self.run_onboarding(play_launch_anim=True)
            return
        self._finish_startup_reveal()

    def _on_reminder_triggered(self, _rid: int, spoken_text: str, is_late: bool):
        prefix = 'Missed Reminder: ' if is_late else 'Reminder: '
        self._pet.play_action_fx('reminder', 3600)
        if spoken_text:
            self._pet.show_bubble(prefix + spoken_text, duration_ms=5500)
            self._chat.append_system_note(prefix + spoken_text)

    def register_shortcuts(self):
        errors = self.hotkeys.register([
            (self._settings.shortcut_toggle_voice, self.toggle_voice),
            (self._settings.shortcut_toggle_pet, self.toggle_pet),
            (getattr(self._settings, 'shortcut_highlight', 'Ctrl+Shift+S'), self.trigger_direct_highlight),
            (self._settings.shortcut_privacy_lock, self.toggle_lock),
        ])
        for error in errors:
            self._chat.append_system_note(error)
        if errors:
            self._pet.show_bubble(errors[0])

    def show_running(self):
        """The user opened the app again while it was already running."""
        self._pet.show()
        self._pet.raise_()
        self._pet.show_bubble('I am already running')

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
            self._chat.raise_()
            self._chat.activateWindow()

    def open_settings(self):
        if self._settings_open:
            return
        self._settings_open = True
        self._cancel_highlights()
        self.hotkeys.clear()
        self._voice_requested = False
        self.live.stop_session(wait=True)
        self._chat.hide()
        dialog = SettingsDialog(self._settings, brain_db=self.brain_db, tool_executor=self.tool_executor)
        bring_window_to_front(dialog)
        accepted = dialog.exec()
        rerun_setup = getattr(dialog, 'rerun_setup_requested', False)
        quit_app = getattr(dialog, 'quit_app_requested', False)
        if accepted:
            self._apply_settings(dialog.build_updated_settings())
        self._settings_open = False
        if quit_app:
            self.shutdown()
            return
        if rerun_setup:
            self.run_onboarding(play_launch_anim=True)
            return
        self.register_shortcuts()

    def send(self, prompt, include_screen=False):
        if self.busy:
            return
        # Handle local /remember, yaad rakho, /memory, /forget commands directly
        mem_reply = self.memory_engine.handle_command(prompt)
        if mem_reply:
            self._pet.play_action_fx('memory', 2400)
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
            if self._locked or self._settings.screen_mode == "Privacy Mode":
                self._chat.append_system_note("Screen sharing blocked by Privacy Lock or Privacy Mode.")
                return
            if getattr(self._settings, 'review_before_sharing', False):
                from src.privacy_ui import request_image
                try:
                    capture = request_image(self)
                except Denied as exc:
                    self._chat.append_system_note(str(exc))
                    return
                if capture is None:
                    self._chat.append_system_note('Screen not shared. Message not sent.')
                    return
            else:
                from src.screen_overlay import capture_live_frame, CaptureBundle, _next_capture_id
                import time as _time
                live_shot = capture_live_frame(getattr(self._settings, 'blocked_apps', ''))
                if live_shot is not None:
                    jpeg_bytes, _fp = live_shot
                    capture = CaptureBundle(
                        full_jpeg=jpeg_bytes,
                        crop_jpeg=b'',
                        cursor_pos=(0, 0),
                        mode='screen',
                        capture_id=_next_capture_id(),
                        window_title='',
                        captured_at=_time.time(),
                    )
                else:
                    self._chat.append_system_note('Screen not shared: a blocked app is visible. Answering without it.')
        self.busy = True
        self._chat.set_busy(True)
        self._chat.begin_assistant_stream()
        if self._live_state == "idle":
            self._pet.set_core_state('thinking')
        self._text_epoch += 1
        epoch = self._text_epoch
        self.text.stream_reply(
            prompt=prompt,
            capture=capture,
            on_chunk=lambda text: self.bridge.text_event.emit(epoch, "chunk", text),
            on_done=lambda text="": self.bridge.text_event.emit(epoch, "done", text),
            on_error=lambda text: self.bridge.text_event.emit(epoch, "error", text),
        )

    def reply(self, text):
        self._chat.begin_assistant_stream()
        self._chat.append_assistant_chunk(text)
        self.finished()

    def finished(self, text=''):
        self.busy = False
        self._chat.set_busy(False)
        self._chat.finish_assistant_stream()
        if self._live_state == "idle":
            self._pet.set_core_state('idle')

    def error(self, message):
        self.finished()
        self._pet.play_action_fx('error', 2000)
        self._chat.append_system_note(message)
        self.voice_status(message)

    def voice_error(self, message):
        self._voice_error = message
        self._chat.append_system_note(message)
        self._pet.play_action_fx('error', 2000)
        self.voice_status(message)

    def voice_state(self, state):
        if state in ("thinking", "connecting"):
            self._voice_error = ""
        self._live_state = state
        sprite = {"silent": "listening", "speaking": "speaking",
                  "listening": "listening", "idle": "thinking" if self.busy else "idle"}
        self._pet.set_core_state(sprite.get(state, "thinking"))
        self._chat.set_voice_state(state)
        if state == "idle":
            self._chat.finish_voice_turn()
            self._voice_requested = False
            self._chat.set_screen_vision(False)
            self.live.set_live_screen_enabled(False)
            if self._voice_error or self._locked or time.monotonic() >= self._sticky_status_until:
                self.voice_status(self._voice_error or ('Privacy locked' if self._locked else 'Mic OFF — click pet or press shortcut'))
        elif state == "listening":
            self.voice_status("Mic ON — listening...")
        elif state == "starting":
            self.voice_status("Opening microphone…")
        elif state == "stopping":
            self.voice_status("Stopping voice…")

    def voice_status(self, message):
        if any(tag in message.lower() for tag in ('auto-paused','unavailable','locked','disconnected','quota')):
            self._sticky_status_until = time.monotonic() + 4
        self._pet.show_bubble(message)
        self.tray.setToolTip((f'Desktop AI Pet v{__version__} | ' + message)[:127])

    def toggle_voice(self):
        if self._settings_open:
            return
        if self.live.is_active() and self._live_state != 'stopping':
            self._voice_requested = False
            self._cancel_highlights()
            self.voice_state("stopping")
            self.live.stop_session()
            return
        if self._locked:
            key = self._settings.shortcut_privacy_lock or 'Privacy Lock'
            self.voice_status(f'Mic locked — press {key} to unlock')
            return
        if not self._settings.effective_api_key():
            self.open_settings()
            return
        self._voice_requested = True
        if self._live_state == "stopping":
            self.voice_state("connecting")
        self._sticky_status_until = 0.0
        self._voice_error = ""
        self._pet.show()
        self.voice_status('Connecting voice...')
        self.live.start_session()

    def toggle_lock(self):
        self._locked = not self._locked
        self._settings.privacy_locked = self._locked
        if self._locked:
            self._voice_requested = False
            self._voice_error = ""
            self.live.set_live_screen_enabled(False)
            self._chat.set_screen_vision(False)
            self.live.stop_session()
            self.text.cancel_images()
            self._cancel_highlights()
        self.underline_monitor.configure(
            trigger=getattr(self._settings, 'underline_drag_trigger', 'Shift + Drag'),
            sound_enabled=bool(getattr(self._settings, 'sound_cues_enabled', True)),
            locked=self._locked or self._settings.screen_mode == "Privacy Mode", blocked_apps=self._settings.blocked_apps,
        )
        self.tool_executor.update_settings(self._settings)
        save_settings(self._settings)
        self._pet.play_action_fx('locked' if self._locked else 'happy', 2000)
        self._pet.show_bubble('Privacy locked' if self._locked else 'Privacy unlocked')

    def shutdown(self):
        self._voice_requested = False
        self._cancel_highlights()
        from src import ocr_worker
        ocr_worker.close()
        self.live.close_preload()
        self.hotkeys.close()
        self.ghost_monitor.stop()
        self.underline_monitor.stop()
        self.direct_draw.hide()
        self.reminder_engine.stop()
        self.network.stop()
        self.live.stop_session(wait=True)
        self.text.cancel_pending()
        self._settings.pet_x, self._settings.pet_y = self._pet.x(), self._pet.y()
        save_settings(self._settings)
        self.brain_db.close()
        self.tray.hide()
        self._pet.close()
        self._chat.close()
        self.app.quit()


def main():
    from src.performance import limit_worker_threads
    limit_worker_threads()
    if '--remove-local-data' in sys.argv or '--uninstall-cleanup' in sys.argv:
        from src.cleanup import cleanup
        try:
            cleanup()
            return 0
        except PermissionError:
            return 2
        except Exception:
            return 1
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    from src.single_instance import SingleInstance
    instance = SingleInstance()
    if not instance.acquire():
        instance.notify()
        return 0
    try:
        owner = DesktopPetApp(app)
        instance.listen(owner.show_running)
        owner.start()
        return app.exec()
    finally:
        instance.release()


if __name__ == '__main__':
    sys.exit(main())
