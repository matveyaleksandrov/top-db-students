import db
from nicegui import app, ui

connection_status = {"ok": False, "message": "Подключение не проверено"}


async def on_startup() -> None:
    ok, msg = await db.init_db()
    connection_status["ok"] = ok
    connection_status["message"] = msg
    print(f"[DB] {msg}")


async def on_shutdown() -> None:
    await db.close_connection()
    print("[DB] Соединение с PostgreSQL закрыто.")


app.on_startup(on_startup)
app.on_shutdown(on_shutdown)


STUDENT_COLUMNS = [
    {"name": "id", "label": "ID", "field": "id", "align": "left", "sortable": True},
    {
        "name": "full_name",
        "label": "ФИО",
        "field": "full_name",
        "align": "left",
        "sortable": True,
    },
    {"name": "group_id", "label": "ID группы", "field": "group_id", "align": "left"},
    {"name": "group_name", "label": "Группа", "field": "group_name", "align": "left"},
]

GROUP_COLUMNS = [
    {
        "name": "id",
        "label": "ID группы",
        "field": "id",
        "align": "left",
        "sortable": True,
    },
    {"name": "name", "label": "Название группы", "field": "name", "align": "left"},
    {
        "name": "student_count",
        "label": "Кол-во студентов",
        "field": "student_count",
        "align": "left",
    },
]


@ui.page("/")
async def index() -> None:
    with ui.header().classes(
        "items-center justify-between bg-slate-800 text-white px-6"
    ):
        ui.label("Студенты").classes("text-lg font-bold")
        with ui.row().classes("items-center gap-4"):
            badge_color = "positive" if connection_status["ok"] else "negative"
            ui.badge(connection_status["message"], color=badge_color).classes(
                "text-sm py-1 px-3"
            )

    with ui.dialog() as confirm_dialog, ui.card().classes("min-w-[340px]"):
        ui.label("Подтверждение удаления").classes("text-lg font-bold")
        confirm_text = ui.label("")
        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Отмена", on_click=lambda: confirm_dialog.submit(False)).props(
                "flat"
            )
            ui.button(
                "Удалить",
                color="negative",
                on_click=lambda: confirm_dialog.submit(True),
            )

    @ui.refreshable
    async def overview_section() -> None:
        if not connection_status["ok"]:
            ui.label(connection_status["message"]).classes("text-red-600 font-medium")
            return

        try:
            students = await db.get_all_students()
            groups = await db.get_groups_with_counts()
        except Exception as e:
            ui.notify(str(e), type="negative")
            return

        with ui.row().classes("w-full gap-6 items-start flex-wrap"):
            with ui.card().classes("flex-1 min-w-[420px]"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Список всех студентов").classes("text-lg font-semibold")
                    ui.button(
                        "Обновить", icon="refresh", on_click=overview_section.refresh
                    ).props("flat dense")
                ui.table(columns=STUDENT_COLUMNS, rows=students, row_key="id").classes(
                    "w-full"
                )

            with ui.card().classes("w-[380px]"):
                ui.label("Учебные группы").classes("text-lg font-semibold")
                ui.table(columns=GROUP_COLUMNS, rows=groups, row_key="id").classes(
                    "w-full"
                )

    with ui.column().classes("w-full max-w-6xl mx-auto p-6"):
        with ui.tabs().classes("w-full") as tabs:
            tab_all = ui.tab("1. Все студенты")
            tab_search = ui.tab("2. Найти студента")
            tab_add = ui.tab("3. Добавить студента")
            tab_edit = ui.tab("4. Изменить данные")
            tab_delete = ui.tab("5. Удалить студента")
            tab_analytics = ui.tab("6. Аналитические запросы")
            tab_reports = ui.tab("7. Отчёты и статистика")
            tab_exit = ui.tab("8. Выход")

        with ui.tab_panels(tabs, value=tab_all).classes("w-full mt-4"):
            with ui.tab_panel(tab_all):
                await overview_section()

            with ui.tab_panel(tab_search), ui.card().classes("w-full"):
                ui.label("Поиск студента по ФИО").classes("text-lg font-semibold")
                with ui.row().classes("w-full items-center gap-3"):
                    search_input = ui.input(
                        label="Фамилия или часть ФИО",
                        placeholder="Например: Иванов",
                    ).classes("w-80")

                    async def do_search() -> None:
                        try:
                            rows = await db.search_students(search_input.value or "")
                            search_table.rows = rows
                            search_table.update()
                            ui.notify(f"Найдено записей: {len(rows)}", type="info")
                        except Exception as e:
                            ui.notify(str(e), type="negative")

                    ui.button("Найти", icon="search", on_click=do_search)
                    search_input.on("keydown.enter", do_search)

                search_table = ui.table(
                    columns=STUDENT_COLUMNS,
                    rows=[],
                    row_key="id",
                ).classes("w-full mt-4")

            with ui.tab_panel(tab_add), ui.card().classes("max-w-md"):
                ui.label("Добавить нового студента").classes("text-lg font-semibold")
                add_fio = ui.input("ФИО студента").classes("w-full")
                add_group_id = ui.number(
                    "ID учебной группы", min=1, precision=0
                ).classes("w-full")

                async def do_add() -> None:
                    if not add_fio.value or not add_fio.value.strip():
                        ui.notify("Введите ФИО студента", type="warning")
                        return
                    if add_group_id.value is None:
                        ui.notify("Введите ID учебной группы", type="warning")
                        return
                    try:
                        student = await db.add_student(
                            add_fio.value, int(add_group_id.value)
                        )
                        ui.notify(
                            f"Добавлен студент: {student.full_name} (ID={student.id})",
                            type="positive",
                        )
                        add_fio.value = ""
                        add_group_id.value = None
                        overview_section.refresh()
                    except Exception as e:
                        ui.notify(str(e), type="negative")

                ui.button("Добавить", icon="person_add", on_click=do_add).classes(
                    "mt-2"
                )

            with ui.tab_panel(tab_edit), ui.card().classes("max-w-md"):
                ui.label("Изменить ФИО студента").classes("text-lg font-semibold")
                edit_id = ui.number("ID студента", min=1, precision=0).classes("w-full")
                edit_fio = ui.input("Новое ФИО").classes("w-full")

                async def do_edit() -> None:
                    if (
                        edit_id.value is None
                        or not edit_fio.value
                        or not edit_fio.value.strip()
                    ):
                        ui.notify("Заполните ID и новое ФИО", type="warning")
                        return
                    try:
                        student = await db.update_student_name(
                            int(edit_id.value), edit_fio.value
                        )
                        ui.notify(
                            f"Обновлено: ID={student.id} → {student.full_name}",
                            type="positive",
                        )
                        edit_id.value = None
                        edit_fio.value = ""
                        overview_section.refresh()
                    except Exception as e:
                        ui.notify(str(e), type="negative")

                ui.button("Сохранить изменения", icon="save", on_click=do_edit).classes(
                    "mt-2"
                )

            with ui.tab_panel(tab_delete), ui.card().classes("max-w-md"):
                ui.label("Удалить студента").classes("text-lg font-semibold")
                del_id = ui.number(
                    "ID студента для удаления", min=1, precision=0
                ).classes("w-full")

                async def do_delete() -> None:
                    if del_id.value is None:
                        ui.notify("Введите ID студента", type="warning")
                        return

                    sid = int(del_id.value)
                    confirm_text.text = (
                        f"Вы действительно хотите удалить студента с ID={sid}?"
                    )
                    confirmed = await confirm_dialog
                    if not confirmed:
                        ui.notify("Удаление отменено", type="info")
                        return

                    try:
                        deleted_name = await db.delete_student(sid)
                        ui.notify(
                            f"Студент '{deleted_name}' (ID={sid}) удалён",
                            type="positive",
                        )
                        del_id.value = None
                        overview_section.refresh()
                    except Exception as e:
                        ui.notify(str(e), type="negative")

                ui.button(
                    "Удалить", icon="delete", color="negative", on_click=do_delete
                ).classes("mt-2")

            with ui.tab_panel(tab_analytics), ui.card().classes("w-full"):
                ui.label("Аналитические SQL-запросы").classes("text-lg font-semibold")
                query_titles = list(db.ANALYTICAL_QUERIES.keys())
                query_select = ui.select(
                    options=query_titles,
                    value=query_titles[0],
                    label="Выберите запрос",
                ).classes("w-full max-w-2xl")
                sql_preview = ui.code(
                    db.ANALYTICAL_QUERIES[query_titles[0]],
                    language="sql",
                ).classes("w-full mt-2")

                async def run_selected_query() -> None:
                    sql = db.ANALYTICAL_QUERIES[query_select.value]
                    sql_preview.set_content(sql)
                    try:
                        cols, rows = await db.run_select_query(sql)
                        analytics_table.columns = cols
                        analytics_table.rows = rows
                        analytics_table.update()
                        ui.notify(f"Получено строк: {len(rows)}", type="positive")
                    except Exception as e:
                        ui.notify(str(e), type="negative")

                query_select.on_value_change(
                    lambda e: sql_preview.set_content(db.ANALYTICAL_QUERIES[e.value])
                )
                ui.button(
                    "Выполнить запрос", icon="play_arrow", on_click=run_selected_query
                ).classes("mt-2")

                analytics_table = ui.table(
                    columns=[], rows=[], row_key="_row_id"
                ).classes("w-full mt-4")

            with ui.tab_panel(tab_reports), ui.card().classes("w-full"):
                ui.label("Отчёты и статистика").classes("text-lg font-semibold")
                report_titles = list(db.REPORTS.keys())
                report_select = ui.select(
                    options=report_titles,
                    value=report_titles[0],
                    label="Выберите отчёт",
                ).classes("w-full max-w-2xl")

                async def run_selected_report() -> None:
                    sql = db.REPORTS[report_select.value]
                    try:
                        cols, rows = await db.run_select_query(sql)
                        report_table.columns = cols
                        report_table.rows = rows
                        report_table.update()
                        ui.notify("Отчёт сформирован", type="positive")
                    except Exception as e:
                        ui.notify(str(e), type="negative")

                ui.button(
                    "Сформировать отчёт",
                    icon="assessment",
                    on_click=run_selected_report,
                ).classes("mt-2")

                report_table = ui.table(columns=[], rows=[], row_key="_row_id").classes(
                    "w-full mt-4"
                )

            with ui.tab_panel(tab_exit):
                with ui.card().classes("max-w-md"):
                    ui.label("Завершение работы").classes("text-lg font-semibold")
                    ui.label(
                        "При нажатии кнопки соединение с PostgreSQL будет закрыто, а приложение остановлено."
                    )

                    async def do_exit() -> None:
                        ui.notify("Закрытие соединения и выход...", type="info")
                        await db.close_connection()
                        app.shutdown()

                    ui.button(
                        "Завершить работу",
                        icon="power_settings_new",
                        color="negative",
                        on_click=do_exit,
                    ).classes("mt-2")


if __name__ == "__main__":
    ui.run(title="Учёт студентов", host="127.0.0.1", port=8080, reload=False)
