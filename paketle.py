"""Tek dosyalık .exe üretir:  python paketle.py  ->  dist\\OkeyYardimcisi.exe   (pip install pyinstaller gerekir)

Hazır kalibrasyon (config.json + templates) pakete konur; kullanıcı kendi kalibrasyonunu yapınca onunki kullanılır.
Solver motoru (solver_fast.py) paketin içine kaynak olarak konur: bkz. yollar.prepare."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def find(name):
    path = os.path.join(HERE, name)
    if not os.path.exists(path):
        sys.exit(f"{name} bulunamadı")
    return path


def icon(path):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (256, 256))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((48, 12, 208, 244), 28, fill="#d64545", outline="#f3c0c0", width=8)
    d.text((128, 126), "8", fill="white", anchor="mm", font=ImageFont.truetype("segoeuib.ttf", 170))
    img.save(path, sizes=[(s, s) for s in (16, 32, 48, 256)])


def main():
    work = tempfile.mkdtemp(prefix="okey_paket_")       # ara dosyalar proje klasörüne (OneDrive) yazılmasın
    icon(os.path.join(work, "okey.ico"))
    data = {find("config.json"): "varsayilan", find("templates"): "varsayilan/templates", find("solver_fast.py"): "motor", find("solver.py"): "."}
    args = [sys.executable, "-m", "PyInstaller", os.path.join(HERE, "uygulama.py"), "--noconfirm", "--clean", "--onefile", "--windowed", "--noupx",
            "--name", "OkeyYardimcisi", "--icon", os.path.join(work, "okey.ico"), "--paths", HERE,
            "--distpath", os.path.join(HERE, "dist"), "--workpath", os.path.join(work, "is"), "--specpath", work,
            "--collect-data", "customtkinter", "--collect-submodules", "numba", "--hidden-import", "numba", "--hidden-import", "oracle",
            "--exclude-module", "solver_fast", "--exclude-module", "numba.tests", "--exclude-module", "pytest", "--exclude-module", "IPython",
            "--exclude-module", "matplotlib", "--exclude-module", "scipy", "--exclude-module", "pandas"]
    for source, target in data.items():
        args += ["--add-data", f"{source}{os.pathsep}{target}"]
    low = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    code = subprocess.run(args, creationflags=low).returncode
    if not code:
        exe = os.path.join(HERE, "dist", "OkeyYardimcisi.exe")
        print(f"Hazır: {exe} ({os.path.getsize(exe) / 1e6:.0f} MB)")
    sys.exit(code)


if __name__ == "__main__":
    main()
