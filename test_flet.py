import flet as ft
def main(page: ft.Page):
    picker = ft.FilePicker()
    page.overlay.append(picker)
    def btn_click(e):
        res = picker.pick_files()
        print("Result:", res)
        page.window_close()
    page.add(ft.ElevatedButton("Pick", on_click=btn_click))
# We won't run this interactively because we don't have a screen
