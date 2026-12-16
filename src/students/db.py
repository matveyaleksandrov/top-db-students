import os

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


async def init_db() -> tuple[bool, str]:
    try:
        await _ensure_database_exists()

        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
            await conn.run_sync(SQLModel.metadata.create_all)

        await _seed_if_empty()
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
