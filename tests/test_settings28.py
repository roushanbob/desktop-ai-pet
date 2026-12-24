"""Exercise the actual Qt settings dialog without accessing accounts or hardware."""
import pytest
from src.config import AppSettings, save_settings, load_settings


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    pytest.importorskip("PySide6.QtWidgets")
    from src import main, audio_quality
    monkeypatch.setattr(audio_quality,"devices",lambda:[(1,"Headset")])
    monkeypatch.setattr(main.SettingsDialog,"_detect_models",lambda *_:None)
    app = main.QApplication.instance() or main.QApplication([])
    d = main.SettingsDialog(AppSettings(api_key="dummy",pet_name="Pixel",voice_speed=103,
        mic_sensitivity=97,work_start=11,frequency=47,live_idle_timeout_seconds=43,
        memory_notes="Name = Aman",blocked_apps="private",tasks=["Study"],
        text_model="legacy",voice_name="Saved",privacy_locked=True))
    d.show()
    app.processEvents()
    yield d
    d.reject()
    d.deleteLater()
    app.processEvents()


def test_pages(panel):
    from PySide6.QtWidgets import QComboBox, QSpinBox, QApplication
    assert panel._stack.count()==panel._sidebar.count()==12
    for i in range(12):
        panel._sidebar.setCurrentRow(i)
        QApplication.processEvents()
        assert panel._stack.currentIndex()==i
        assert panel._stack.currentWidget().horizontalScrollBar().maximum()==0
    assert all(not b.isEditable() for b in panel.findChildren(QComboBox))
    assert not panel.findChildren(QSpinBox)
    s=panel.build_updated_settings()
    assert (s.voice_speed,s.mic_sensitivity,s.frequency,s.live_idle_timeout_seconds)==(103,97,47,43)
    assert (s.text_model,s.voice_name)==("legacy","Saved")


def test_save_reopen(panel,tmp_path):
    panel._theme.setCurrentText("Ocean")
    panel._language.setCurrentText("Auto")
    panel._sleep.setValue(600)
    panel.audio_panel.device.setCurrentIndex(1)
    panel.audio_panel.speed.setValue(115)
    panel.audio_panel.sensitivity.setValue(75)
    panel._offline_model.setCurrentIndex(1)
    panel._pet_size.setValue(175)
    panel.prefs.start.setValue(8)
    panel._vt_hold.click()
    panel.accept()
    assert panel.result()==1
    save_settings(panel.build_updated_settings(),tmp_path)
    d=type(panel)(load_settings(tmp_path))
    s=d.build_updated_settings()
    assert (s.language,s.settings_theme,s.voice_speed,s.mic_sensitivity)==("Auto","Ocean",115,75)
    assert (s.mic_name,s.work_start,s.sleep_timeout_seconds,s.pet_size)==("Headset",8,600,175)
    assert s.offline_model=="base" and s.voice_typing_hold
    d.reject()


def test_reset_and_cancel(panel,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox,"question",lambda *_:QMessageBox.Yes)
    panel._theme.setCurrentText("Forest")
    panel.reset_btn.click()
    s=panel.build_updated_settings()
    assert (s.api_key,s.pet_name,s.blocked_apps,s.tasks)==("dummy","Pixel","private",["Study"])
    assert s.privacy_locked and s.memory_notes=="Name = Aman"
    assert (s.work_start,s.voice_speed,s.frequency,s.settings_theme)==(9,100,45,"Midnight")
    panel.reject()
    assert panel._settings.voice_speed==103


def test_record_keys(panel,monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox, QPushButton
    panel._sidebar.setCurrentRow(10)
    b=panel._sc_toggle_voice
    b.click()
    QTest.keyClick(b,Qt.Key_K,Qt.ControlModifier | Qt.AltModifier)
    assert b.value=="Ctrl+Alt+K" and not b.active
    b.click()
    QTest.keyClick(b,Qt.Key_Escape)
    assert b.value=="Ctrl+Alt+K" and panel.isVisible()
    c=panel._custom_sc_keys
    c.click()
    QTest.keyClick(c,Qt.Key_F7,Qt.ControlModifier)
    next(x for x in panel.findChildren(QPushButton) if x.text()=="+ Add").click()
    assert panel.build_updated_settings().custom_shortcuts==[dict(keys="Ctrl+F7",command="Chrome kholo")]
    errors=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *a:errors.append(a))
    b.setShortcutValue("Ctrl+Shift+P")
    panel.accept()
    assert errors and panel.isVisible()


def test_picker(panel):
    from PySide6.QtCore import QDate
    date,hour,minute,message,button=panel.prefs.picker
    date.setDate(QDate.currentDate().addDays(1))
    hour.setValue(9)
    minute.setValue(7)
    message.setText("Go for a walk")
    button.click()
    assert panel.build_updated_settings().reminders.endswith("09:07 Go for a walk")


def test_setup_choices(panel):
    from src.setup_wizard import SetupWizardDialog
    wizard=SetupWizardDialog(AppSettings())
    assert not wizard._wake_phrase.isEditable()
    wizard._wake_phrase.setCurrentText("alexa")
    assert wizard.build_settings().wake_word_model=="alexa"
    wizard.reject()
