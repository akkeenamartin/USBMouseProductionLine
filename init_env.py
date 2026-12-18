"""Create new local credentials once. Existing .env files are never replaced."""
from pathlib import Path
import secrets
from database import read_env


def main():
    path = Path(__file__).with_name(".env")
    text = ("INFLUX_URL=http://localhost:8087\nINFLUX_PORT=8087\n"
            "INFLUX_ORG=usb-mouse\nINFLUX_BUCKET=mouse-production\n"
            "INFLUX_USERNAME=mouse-admin\n"
            f"INFLUX_PASSWORD={secrets.token_urlsafe(24)}\n"
            f"INFLUX_TOKEN={secrets.token_hex(32)}\nPRODUCTION_LINE=A\n")
    try:
        with path.open("x", encoding="utf-8") as target:
            target.write(text)
    except FileExistsError:
        print("Existing InfluxDB settings preserved.")
    else:
        print("Created local .env credentials. Do not commit this file.")
    existing = read_env(path)
    defaults = {"GRAFANA_PORT": "3001", "GRAFANA_ADMIN_USER": "mouse-admin",
                "GRAFANA_ADMIN_PASSWORD": secrets.token_urlsafe(24)}
    missing = {key: value for key, value in defaults.items() if key not in existing}
    if missing:
        with path.open("a", encoding="utf-8") as target:
            target.write("\n" + "\n".join(f"{key}={value}" for key, value in missing.items()) + "\n")
        print("Added missing Grafana settings; existing values were not replaced.")


if __name__ == "__main__":
    main()
