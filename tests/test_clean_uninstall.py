from pathlib import Path
from unittest.mock import MagicMock
import pytest
from src import cleanup,config


def test_clean_reinstall(tmp_path):
    directory=tmp_path/cleanup.APP
    config.save_settings(config.AppSettings(api_key="test-only",setup_completed=True,
        memory_notes="test",tasks=["task"],reminders="alert",custom_shortcuts=[{"keys":"Alt+T","command":"test"}]),directory)
    assert config.load_settings(directory).setup_completed
    for name in cleanup.FOLDERS:
        folder=directory/name/"nested"
        folder.mkdir(parents=True)
        (folder/"test.dat").write_text("test")
    for name in cleanup.FILES[1:]:
        (directory/name).write_text("test")
    other=tmp_path/"personal.png"
    other.write_text("keep")
    cleanup.clean_profile(tmp_path)
    assert not directory.exists()
    cleanup.clean_profile(tmp_path)
    assert other.read_text()=="keep"
    fresh=config.load_settings(directory)
    assert not any([fresh.setup_completed,fresh.api_key,fresh.tasks,fresh.memory_notes,
                    fresh.reminders,fresh.custom_shortcuts])


def test_keep_unrelated_files(tmp_path):
    root=tmp_path/cleanup.APP
    root.mkdir()
    (root/"settings.json").write_text("test")
    (root/"photo.jpg").write_text("keep")
    cleanup.clean_profile(tmp_path)
    assert (root/"photo.jpg").read_text()=="keep"
    assert not (root/"settings.json").exists()


def test_refuse_linked_root(tmp_path,monkeypatch):
    root=tmp_path/cleanup.APP
    root.mkdir()
    monkeypatch.setattr(cleanup,'linked',lambda path:True)
    with pytest.raises(ValueError):
        cleanup.clean_profile(tmp_path)
    assert root.exists()


@pytest.mark.parametrize("path",["",".",".."])
def test_no_relative_cleanup(path):
    with pytest.raises(ValueError):
        cleanup.clean_profile(path)


def test_registry_scope():
    reg=MagicMock()
    cleanup.clean_startup(reg)
    assert reg.DeleteValue.call_count==2
    assert all(call.args[1]=="DesktopPetAI" for call in reg.DeleteValue.call_args_list)
    assert all(call.args[0]==reg.HKEY_CURRENT_USER for call in reg.OpenKey.call_args_list)
    reg.DeleteKey.assert_not_called()
    reg.OpenKey.side_effect=FileNotFoundError()
    cleanup.clean_startup(reg)


@pytest.mark.parametrize("running,fail,result",[(False,False,0),(True,False,2),(False,True,3)])
def test_uninstall_entry(monkeypatch,running,fail,result):
    from src import main
    monkeypatch.setattr(main,'QApplication',MagicMock())
    monkeypatch.setattr(main,'QIcon',MagicMock())
    monkeypatch.setattr(main,'_enable_windows_dpi_awareness',lambda:None)
    monkeypatch.setattr(main,'_acquire_single_instance',lambda *_:None if running else object())
    monkeypatch.setattr(main.sys,'argv',['DesktopPetAI.exe','--uninstall-cleanup'])
    monkeypatch.setattr(main,'load_settings',lambda:pytest.fail('must not recreate profile'))
    fn=MagicMock(side_effect=PermissionError() if fail else None)
    monkeypatch.setattr(cleanup,'cleanup',fn)
    assert main.main()==result
    assert fn.call_count==int(not running)


def test_installer():
    root=Path(__file__).resolve().parents[1]
    text=(root/'build/installer.iss').read_text(encoding='utf8')
    assert 'CurUninstallStep = usUninstall' in text
    assert '--uninstall-cleanup' in text and 'ewWaitUntilTerminated' in text
    assert '--remove-local-data' in (root/'Remove-Local-Data.bat').read_text()
