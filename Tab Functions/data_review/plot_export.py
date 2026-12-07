import json
import subprocess
import sys


EXPORT_FORMATS = {
    'png': ('PNG', ('.png',)),
    'jpeg': ('JPEG', ('.jpg', '.jpeg')),
    'svg': ('SVG', ('.svg',)),
    'pdf': ('PDF', ('.pdf',)),
}


def choose_save_path(
    suggested_name: str, image_format: str = 'png', title: str = 'Save Plot',
) -> str | None:
    import tkinter as tk
    from tkinter import filedialog

    label, suffixes = EXPORT_FORMATS[image_format]
    patterns = tuple(f'*{suffix}' for suffix in suffixes)

    root = tk.Tk()
    try:
        root.withdraw()
        root.attributes('-topmost', True)

        path = filedialog.asksaveasfilename(
            parent=root,
            title=title,
            initialfile=suggested_name,
            defaultextension=suffixes[0],
            filetypes=[(f'{label} files', patterns)],
        )
        return path or None
    finally:
        root.destroy()


def request_save_path(
    suggested_name: str, image_format: str = 'png', title: str = 'Save Plot',
) -> str | None:
    result = subprocess.run(
        [sys.executable, '-B', __file__, suggested_name, image_format, title],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
    )

    if result.returncode != 0:
        details = result.stderr.decode(errors='replace').strip().splitlines()
        raise RuntimeError(details[-1] if details else 'Could not open Save As.')

    return json.loads(result.stdout)


if __name__ == '__main__':
    suggested_name = sys.argv[1] if len(sys.argv) > 1 else 'flight_plot.png'
    image_format = sys.argv[2] if len(sys.argv) > 2 else 'png'
    title = sys.argv[3] if len(sys.argv) > 3 else 'Save Plot'
    print(json.dumps(choose_save_path(suggested_name, image_format, title)))