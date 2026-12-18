import os
from decimal import Decimal

import asyncpg
from sqlalchemy import func, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import Field, SQLModel, col, select
from sqlmodel.ext.asyncio.session import AsyncSession

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/university_db",
)

engine = create_async_engine(DATABASE_URL, echo=False)

async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Group(SQLModel, table=True):
    __tablename__ = "groups"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=100, unique=True)


class Student(SQLModel, table=True):
    __tablename__ = "students"

    id: int | None = Field(default=None, primary_key=True)
    full_name: str = Field(max_length=255)
    group_id: int = Field(foreign_key="groups.id")


class Subject(SQLModel, table=True):
    __tablename__ = "subjects"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=150, unique=True)


class Grade(SQLModel, table=True):
    __tablename__ = "grades"

    id: int | None = Field(default=None, primary_key=True)
    student_id: int = Field(foreign_key="students.id")
    subject_id: int = Field(foreign_key="subjects.id")
    grade: int = Field(ge=2, le=5)


async def _ensure_database_exists() -> None:
    url = make_url(DATABASE_URL)
    db_name = url.database
    if not db_name or db_name == "postgres":
        return

    conn = await asyncpg.connect(
        user=url.username,
        password=url.password,
        host=url.host or "localhost",
        port=url.port or 5432,
        database="postgres",
    )
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1",
            db_name,
        )
        if not exists:
            safe_name = db_name.replace('"', '""')
            await conn.execute(f'CREATE DATABASE "{safe_name}"')
            print(f"[DB] База данных '{db_name}' создана.")
    finally:
        await conn.close()


async def _seed_if_empty() -> None:
    async with async_session_factory() as session:
        try:
            existing_group = (await session.exec(select(Group).limit(1))).first()
            if existing_group is not None:
                return

            g1 = Group(name="ИС-21")
            g2 = Group(name="ПИ-22")
            g3 = Group(name="КБ-23")
            session.add_all([g1, g2, g3])
            await session.flush()

            session.add_all(
                [
                    Student(full_name="Иванов Иван Иванович", group_id=g1.id),
                    Student(full_name="Петрова Анна Сергеевна", group_id=g1.id),
                    Student(full_name="Сидоров Алексей Дмитриевич", group_id=g2.id),
                    Student(full_name="Козлова Мария Андреевна", group_id=g2.id),
                    Student(full_name="Смирнов Дмитрий Олегович", group_id=g3.id),
                ]
            )
            await session.commit()
            print("[DB] Таблицы были пустыми — добавлены стартовые данные.")
        except SQLAlchemyError:
            await session.rollback()
            raise


async def _seed_subjects_and_grades_if_empty() -> None:
    async with async_session_factory() as session:
        try:
            existing_subject = (await session.exec(select(Subject).limit(1))).first()
            if existing_subject is not None:
                return

            sub1 = Subject(name="Базы данных")
            sub2 = Subject(name="Программирование")
            sub3 = Subject(name="Математика")
            session.add_all([sub1, sub2, sub3])
            await session.flush()

            students = (await session.exec(select(Student).order_by(Student.id))).all()
            if students:
                sample_grades = [5, 4, 5, 3, 4]
                grades_to_add = []
                for idx, st in enumerate(students[:5]):
                    grades_to_add.append(
                        Grade(
                            student_id=st.id,
                            subject_id=sub1.id,
                            grade=sample_grades[idx % len(sample_grades)],
                        )
                    )
                    grades_to_add.append(
                        Grade(
                            student_id=st.id,
                            subject_id=sub2.id,
                            grade=5 if idx % 2 == 0 else 4,
                        )
                    )
                if len(students) >= 2:
                    grades_to_add.append(
                        Grade(student_id=students[0].id, subject_id=sub3.id, grade=5)
                    )
                    grades_to_add.append(
                        Grade(student_id=students[1].id, subject_id=sub3.id, grade=3)
                    )
                session.add_all(grades_to_add)

            await session.commit()
            print("[DB] Добавлены стартовые дисциплины и оценки.")
        except SQLAlchemyError:
            await session.rollback()
            raise


async def init_db() -> tuple[bool, str]:
    try:
        await _ensure_database_exists()

        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
            await conn.run_sync(SQLModel.metadata.create_all)

        await _seed_if_empty()
        await _seed_subjects_and_grades_if_empty()
        return True, "Успешное подключение к PostgreSQL"
    except Exception as e:
        return False, f"Ошибка подключения к PostgreSQL: {e}"


async def close_connection() -> None:
    await engine.dispose()


async def get_all_students() -> list[dict]:
    try:
        async with async_session_factory() as session:
            stmt = (
                select(Student.id, Student.full_name, Student.group_id, Group.name)
                .outerjoin(Group, Student.group_id == Group.id)
                .order_by(Student.id)
            )
            result = await session.exec(stmt)
            return [
                {
                    "id": s_id,
                    "full_name": full_name,
                    "group_id": g_id,
                    "group_name": g_name or "—",
                }
                for s_id, full_name, g_id, g_name in result.all()
            ]
    except SQLAlchemyError as e:
        raise RuntimeError(f"Ошибка при получении списка студентов: {e}") from e


async def get_groups_with_counts() -> list[dict]:
    try:
        async with async_session_factory() as session:
            stmt = (
                select(
                    Group.id,
                    Group.name,
                    func.count(Student.id).label("student_count"),
                )
                .outerjoin(Student, Group.id == Student.group_id)
                .group_by(Group.id, Group.name)
                .order_by(Group.id)
            )
            result = await session.exec(stmt)
            return [
                {"id": g_id, "name": g_name, "student_count": count}
                for g_id, g_name, count in result.all()
            ]
    except SQLAlchemyError as e:
        raise RuntimeError(f"Ошибка при получении групп: {e}") from e


async def search_students(query: str) -> list[dict]:
    try:
        async with async_session_factory() as session:
            stmt = (
                select(Student.id, Student.full_name, Student.group_id, Group.name)
                .outerjoin(Group, Student.group_id == Group.id)
                .where(col(Student.full_name).ilike(f"%{query.strip()}%"))
                .order_by(Student.id)
            )
            result = await session.exec(stmt)
            return [
                {
                    "id": s_id,
                    "full_name": full_name,
                    "group_id": g_id,
                    "group_name": g_name or "—",
                }
                for s_id, full_name, g_id, g_name in result.all()
            ]
    except SQLAlchemyError as e:
        raise RuntimeError(f"Ошибка поиска: {e}") from e


async def add_student(full_name: str, group_id: int) -> Student:
    async with async_session_factory() as session:
        try:
            student = Student(full_name=full_name.strip(), group_id=group_id)
            session.add(student)
            await session.commit()
            await session.refresh(student)
            return student
        except IntegrityError as e:
            await session.rollback()
            raise ValueError(
                f"Нарушение ограничения внешнего ключа: группа с ID={group_id} не существует."
            ) from e
        except SQLAlchemyError as e:
            await session.rollback()
            raise RuntimeError(f"Ошибка БД при добавлении: {e}") from e


async def update_student_name(student_id: int, new_full_name: str) -> Student:
    async with async_session_factory() as session:
        try:
            student = await session.get(Student, student_id)
            if not student:
                raise LookupError(f"Студент с ID={student_id} не найден.")

            student.full_name = new_full_name.strip()
            session.add(student)
            await session.commit()
            await session.refresh(student)
            return student
        except LookupError:
            raise
        except SQLAlchemyError as e:
            await session.rollback()
            raise RuntimeError(f"Ошибка БД при обновлении: {e}") from e


async def delete_student(student_id: int) -> str:
    async with async_session_factory() as session:
        try:
            student = await session.get(Student, student_id)
            if not student:
                raise LookupError(f"Студент с ID={student_id} не найден.")

            deleted_name = student.full_name
            await session.delete(student)
            await session.commit()
            return deleted_name
        except IntegrityError as e:
            await session.rollback()
            raise ValueError(
                f"Невозможно удалить студента ID={student_id}: "
                "на него ссылаются записи в других таблицах (Foreign Key)."
            ) from e
        except LookupError:
            raise
        except SQLAlchemyError as e:
            await session.rollback()
            raise RuntimeError(f"Ошибка БД при удалении: {e}") from e


ANALYTICAL_QUERIES: dict[str, str] = {
    "1. WHERE: студенты группы 1": (
        "SELECT id, full_name, group_id\n"
        "FROM students\n"
        "WHERE group_id = 1\n"
        "ORDER BY id;"
    ),
    "2. ORDER BY: все студенты по алфавиту": (
        "SELECT id, full_name, group_id\nFROM students\nORDER BY full_name ASC;"
    ),
    "3. JOIN (2 таблицы): студенты и их группы": (
        "SELECT s.id, s.full_name, g.name AS group_name\n"
        "FROM students s\n"
        "INNER JOIN groups g ON s.group_id = g.id\n"
        "ORDER BY s.id;"
    ),
    "4. JOIN (3 таблицы): студенты, дисциплины и оценки": (
        "SELECT s.full_name, sub.name AS subject_name, gr.grade\n"
        "FROM grades gr\n"
        "INNER JOIN students s ON gr.student_id = s.id\n"
        "INNER JOIN subjects sub ON gr.subject_id = sub.id\n"
        "ORDER BY s.full_name, sub.name;"
    ),
    "5. Агрегатные функции: общая статистика оценок": (
        "SELECT\n"
        "    COUNT(*) AS total_grades,\n"
        "    ROUND(AVG(grade), 2) AS avg_grade,\n"
        "    MIN(grade) AS min_grade,\n"
        "    MAX(grade) AS max_grade\n"
        "FROM grades;"
    ),
    "6. GROUP BY: средний балл по каждой дисциплине": (
        "SELECT\n"
        "    sub.name AS subject_name,\n"
        "    COUNT(gr.id) AS grades_count,\n"
        "    ROUND(AVG(gr.grade), 2) AS avg_grade\n"
        "FROM subjects sub\n"
        "LEFT JOIN grades gr ON sub.id = gr.subject_id\n"
        "GROUP BY sub.id, sub.name\n"
        "ORDER BY avg_grade DESC;"
    ),
    "7. HAVING: группы, где учится 2 и более студентов": (
        "SELECT\n"
        "    g.name AS group_name,\n"
        "    COUNT(s.id) AS student_count\n"
        "FROM groups g\n"
        "INNER JOIN students s ON g.id = s.group_id\n"
        "GROUP BY g.id, g.name\n"
        "HAVING COUNT(s.id) >= 2\n"
        "ORDER BY student_count DESC;"
    ),
    "8. Подзапрос: студенты с оценкой выше среднего балла": (
        "SELECT DISTINCT s.id, s.full_name, gr.grade\n"
        "FROM students s\n"
        "INNER JOIN grades gr ON s.id = gr.student_id\n"
        "WHERE gr.grade > (SELECT AVG(grade) FROM grades)\n"
        "ORDER BY gr.grade DESC, s.full_name;"
    ),
}

REPORTS: dict[str, str] = {
    "Отчёт 1. Общее количество студентов с оценкой 5": (
        "SELECT\n"
        "    COUNT(DISTINCT s.id) AS students_with_5,\n"
        "    COUNT(gr.id) AS total_fives\n"
        "FROM students s\n"
        "INNER JOIN grades gr ON s.id = gr.student_id\n"
        "WHERE gr.grade = 5;"
    ),
    "Отчёт 2. Список групп, где учится 2 и более студентов": (
        "SELECT\n"
        "    g.name AS group_name,\n"
        "    COUNT(s.id) AS students_count\n"
        "FROM groups g\n"
        "INNER JOIN students s ON g.id = s.group_id\n"
        "GROUP BY g.id, g.name\n"
        "HAVING COUNT(s.id) >= 2\n"
        "ORDER BY students_count DESC;"
    ),
    "Отчёт 3. Сводная успеваемость по учебным группам": (
        "SELECT\n"
        "    g.name AS group_name,\n"
        "    COUNT(DISTINCT s.id) AS students_count,\n"
        "    COUNT(gr.id) AS grades_count,\n"
        "    COALESCE(ROUND(AVG(gr.grade), 2), 0) AS avg_grade\n"
        "FROM groups g\n"
        "LEFT JOIN students s ON g.id = s.group_id\n"
        "LEFT JOIN grades gr ON s.id = gr.student_id\n"
        "GROUP BY g.id, g.name\n"
        "ORDER BY avg_grade DESC;"
    ),
}


async def run_select_query(sql: str) -> tuple[list[dict], list[dict]]:
    try:
        async with async_session_factory() as session:
            result = await session.execute(text(sql))
            keys = list(result.keys())
            columns = [
                {"name": k, "label": k, "field": k, "align": "left", "sortable": True}
                for k in keys
            ]
            rows = []
            for idx, row in enumerate(result.mappings().all()):
                item = {"_row_id": idx}
                for k in keys:
                    val = row[k]
                    if isinstance(val, Decimal):
                        val = float(val)
                    item[k] = "—" if val is None else val
                rows.append(item)
            return columns, rows
    except SQLAlchemyError as e:
        raise RuntimeError(f"Ошибка при выполнении SQL-запроса: {e}") from e
