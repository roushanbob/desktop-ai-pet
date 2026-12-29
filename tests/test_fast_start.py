from pathlib import Path
import sys
import subprocess


def test_light_import_from_unrelated_directory(tmp_path):
    launcher = Path(__file__).resolve().parents[1] / "start_pet.py"
    code = """import runpy,sys
sys.path.insert(0,sys.argv[1])
import src.main
assert 'scipy.signal' not in sys.modules
src.main.main=lambda: 0
runpy.run_path(sys.argv[2],run_name='__main__')
"""
    subprocess.run([sys.executable,"-c",code,str(launcher.parent),str(launcher)],
                   cwd=tmp_path,check=True,timeout=45)
