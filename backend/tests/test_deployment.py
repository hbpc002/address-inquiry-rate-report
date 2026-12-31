import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
TEMPLATE = BACKEND / "app" / "templates" / "contract_roster_template.xlsx"


def test_backend_image_starts_reminder_worker_with_api():
    dockerfile = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    start_script = (BACKEND / "start.sh").read_text(encoding="utf-8")

    assert "COPY start.sh ./" in dockerfile
    assert 'CMD ["/app/start.sh"]' in dockerfile
    assert "python -m app.workers.contract_reminder_worker" in start_script
    assert "exec uvicorn app.main:app --host 0.0.0.0 --port 8000" in start_script
    subprocess.run(["sh", "-n", str(BACKEND / "start.sh")], check=True)


def test_backend_image_ships_contract_roster_template():
    ignore = (BACKEND / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert TEMPLATE.is_file()
    assert TEMPLATE.stat().st_size > 0
    assert "*.xlsx" in ignore
    assert "!app/templates/contract_roster_template.xlsx" in [line.strip() for line in ignore]
