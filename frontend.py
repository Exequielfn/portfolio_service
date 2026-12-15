import os

import flet as ft
import requests

API_URL = os.getenv("API_URL", "http://localhost:8000/optimize-portfolio")

# Terminal-like light theme: white background, blue details.
BG = "#FFFFFF"
BLUE = "#0B57D0"
BLUE_SOFT = "#E8F1FF"
TEXT = "#1F2937"
MUTED = "#5F6B7A"
BORDER = "#B7D3FF"
MONO = "Consolas, 'Courier New', monospace"


def main(page: ft.Page):
    page.title = "Portfolio Optimizer"
    page.bgcolor = BG
    page.padding = 24
    page.scroll = ft.ScrollMode.AUTO
    page.theme_mode = ft.ThemeMode.LIGHT

    status = ft.Text("ready", size=12, color=MUTED, font_family=MONO, selectable=True)
    output = ft.Text(
        "Output will appear here.",
        size=12,
        color=TEXT,
        font_family=MONO,
        selectable=True,
    )

    risk_field = ft.TextField(
        label="Risk_level (annual vol, e.g. 0.20)",
        value="0.20",
        width=420,
        border_color=BORDER,
        focused_border_color=BLUE,
        color=TEXT,
        label_style=ft.TextStyle(color=BLUE, font_family=MONO),
        text_style=ft.TextStyle(color=TEXT, font_family=MONO),
    )
    max_weight_field = ft.TextField(
        label="max_weight (per asset, e.g. 0.30)",
        value="0.30",
        width=420,
        border_color=BORDER,
        focused_border_color=BLUE,
        color=TEXT,
        label_style=ft.TextStyle(color=BLUE, font_family=MONO),
        text_style=ft.TextStyle(color=TEXT, font_family=MONO),
    )

    selected_file = ft.Text("file: (none)  -> using bundled default CSV", size=12, color=MUTED, font_family=MONO)
    picked_path = {"path": None, "name": None}

    def on_pick(e: ft.FilePickerResultEvent):
        if e.files:
            picked_path["path"] = e.files[0].path
            picked_path["name"] = e.files[0].name
            selected_file.value = f"file: {e.files[0].name}"
        else:
            picked_path["path"] = None
            picked_path["name"] = None
            selected_file.value = "file: (none)  -> using bundled default CSV"
        page.update()

    picker = ft.FilePicker(on_result=on_pick)
    page.services.append(picker)

    def pick_file(_):
        picker.pick_files(allow_multiple=False, allowed_extensions=["csv"])

    def clear_file(_):
        picked_path["path"] = None
        picked_path["name"] = None
        selected_file.value = "file: (none)  -> using bundled default CSV"
        page.update()

    def format_result(data: dict) -> str:
        lines = []
        lines.append("=== OPTIMIZATION RESULT ===")
        lines.append(f"risk_level            : {data.get('risk_level')}")
        lines.append(f"max_weight            : {data.get('max_weight')}")
        lines.append(f"n_assets              : {data.get('n_assets')}")
        lines.append(f"expected_annual_return: {data.get('expected_annual_return')}")
        lines.append(f"annual_volatility     : {data.get('annual_volatility')}")
        lines.append(f"sharpe_ratio          : {data.get('sharpe_ratio')}")
        lines.append("")
        lines.append("--- weights ---")
        weights = data.get("weights", {})
        # show non-zero first, then zeros
        items = sorted(weights.items(), key=lambda kv: (-float(kv[1]), kv[0]))
        for ticker, w in items:
            marker = "*" if float(w) > 0 else " "
            lines.append(f"{marker} {ticker:<8} {float(w):>10.6f}  ({float(w)*100:>7.2f}%)")
        return "\n".join(lines)

    def optimize(_):
        status.value = "running POST /optimize-portfolio ..."
        status.color = BLUE
        output.value = "..."
        page.update()
        try:
            risk = float(risk_field.value.strip())
            max_w = float(max_weight_field.value.strip())
            data = {"Risk_level": str(risk), "max_weight": str(max_w)}
            files = None
            opened = None
            if picked_path["path"]:
                opened = open(picked_path["path"], "rb")
                files = {"file": (picked_path["name"], opened, "text/csv")}
            try:
                resp = requests.post(API_URL, data=data, files=files, timeout=30)
            finally:
                if opened:
                    opened.close()

            if resp.headers.get("content-type", "").startswith("application/json"):
                body = resp.json()
            else:
                body = {"detail": resp.text}

            if resp.ok:
                status.value = f"ok ({resp.status_code})  {API_URL}"
                status.color = "#0A7A3D"
                output.value = format_result(body) if isinstance(body, dict) and "weights" in body else str(body)
            else:
                detail = body.get("detail", body) if isinstance(body, dict) else body
                status.value = f"error ({resp.status_code})"
                status.color = "#B42318"
                output.value = f"ERROR: {detail}"
        except Exception as ex:
            status.value = "error"
            status.color = "#B42318"
            output.value = f"ERROR: {ex}"
        page.update()

    header = ft.Container(
        content=ft.Column(
            [
                ft.Text("portfolio-optimizer$", size=14, color=BLUE, font_family=MONO, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Markowitz mean-variance optimizer  |  white/blue terminal UI",
                    size=20,
                    color=TEXT,
                    weight=ft.FontWeight.W_600,
                ),
                ft.Text(
                    f"endpoint: POST {API_URL}",
                    size=12,
                    color=MUTED,
                    font_family=MONO,
                    selectable=True,
                ),
            ],
            spacing=4,
        ),
        padding=ft.Padding(left=0, top=0, right=0, bottom=8),
    )

    input_panel = ft.Container(
        content=ft.Column(
            [
                ft.Text("> input", size=13, color=BLUE, font_family=MONO, weight=ft.FontWeight.BOLD),
                risk_field,
                max_weight_field,
                ft.Row(
                    [
                        ft.Button("pick csv", on_click=pick_file),
                        ft.TextButton("clear file", on_click=clear_file),
                    ],
                    spacing=8,
                ),
                selected_file,
                ft.Row(
                    [
                        ft.FilledButton("run optimize", on_click=optimize),
                    ],
                    spacing=8,
                ),
                ft.Text(f"status: ", size=12, color=MUTED, font_family=MONO),
                status,
            ],
            spacing=10,
        ),
        bgcolor=BG,
        border=ft.Border.all(1, BORDER),
        border_radius=10,
        padding=20,
        width=520,
    )

    output_panel = ft.Container(
        content=ft.Column(
            [
                ft.Text("> output", size=13, color=BLUE, font_family=MONO, weight=ft.FontWeight.BOLD),
                ft.Container(
                    content=output,
                    bgcolor=BLUE_SOFT,
                    border=ft.Border.all(1, BORDER),
                    border_radius=8,
                    padding=14,
                    width=700,
                ),
            ],
            spacing=10,
        ),
        bgcolor=BG,
        border=ft.Border.all(1, BORDER),
        border_radius=10,
        padding=20,
        expand=True,
    )

    page.add(
        header,
        ft.Divider(color=BORDER, height=20),
        ft.Row([input_panel, output_panel], spacing=16, vertical_alignment=ft.CrossAxisAlignment.START, wrap=True),
    )


if __name__ == "__main__":
    # Local/dev: opens web browser. On Render use the CLI command from README.
    port = int(os.getenv("PORT", "8550"))
    ft.run(main, view=ft.AppView.WEB_BROWSER, host="0.0.0.0", port=port)

