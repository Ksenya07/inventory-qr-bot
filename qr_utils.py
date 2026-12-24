from pathlib import Path
import qrcode


def build_device_link(bot_username: str, inv_number: str) -> str:
    clean_username = bot_username.strip().lstrip("@")
    clean_inv = inv_number.strip().upper()
    slash = chr(47)
    return f"https:{slash}{slash}t.me{slash}{clean_username}?start={clean_inv}"


def generate_device_qr(
    bot_username: str,
    inv_number: str,
    output_dir: str = "qr_codes",
) -> Path:
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    link = build_device_link(bot_username, inv_number)
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(link)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    file_path = target_dir / f"{inv_number.strip().upper()}.png"
    img.save(file_path)
    return file_path
