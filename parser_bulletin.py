"""Парсинг информации об итогах торгов с сайта биржи и
сохранение полученных данных в базу с помощью sqlalchemy"""

from datetime import date, datetime

import pandas as pd
import requests
from sqlalchemy import Column, Date, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy_utils import create_database, database_exists

from config import DB_HOST, DB_NAME, DB_PASS, DB_PORT, DB_USER

URL = "https://spimex.com/files/35572/?sphrase_id=385038"


def download_bulletin(url: str, file_name: str):
    """Скачиваем бюллетень и сохраняем в файл"""

    try:
        response = requests.get(url)
        response.raise_for_status()  # Проверка на ошибки HTTP (ошибка, если != 2..)
    except Exception as e:
        print(f"Ошибка при загрузке файла: {e}")
    with open(file_name, "wb") as file:
        file.write(response.content)


def parse_exel(file_name: str) -> tuple[pd.DataFrame, date]:
    """Парсим данные из таблицы Единица измерения: Метрическая тонна»,
    где по столбцу «Количество Договоров, шт.» значения больше 0"""

    data_init = pd.read_excel(file_name)

    # Ищем номер строки с заголовком нужной таблицы
    start_index = None
    table_header = "Единица измерения: Метрическая тонна"
    for index, row in data_init.iterrows():  # Пробегаем по dataframe
        if table_header in str(row.values):
            start_index = index

    # Парсим дату торгов (указана в начале файла)
    date_trade = None
    for i in range(10):
        for j in range(10):
            if "Дата торгов" in str(data_init.iloc[i, j]):
                date_trade = data_init.iloc[i, j][14:]  # Оставляем только цифры
                date_trade = pd.to_datetime(date_trade).date()
                break
        if date_trade is not None:
            break

    # Отсекаем ненужную таблицу в начеле
    data = data_init.iloc[start_index + 2 :]
    data.columns = data_init.iloc[start_index + 1]

    # Преобразуем данные в числа, фильтруем и устраняем некорректные значения
    column_name = "Количество\nДоговоров,\nшт."
    data = data[pd.to_numeric(data[column_name], errors="coerce") > 0]

    # Устраняем значения Null в указанных столбцах
    data = data.dropna(
        subset=["Объем\nДоговоров\nв единицах\nизмерения", "Обьем\nДоговоров,\nруб."]
    )

    return data, date_trade


class Base(DeclarativeBase):
    """Базовый класс для всех моделей, в который можно занести общий функционал"""

    pass


class SpimexTradingResults(Base):
    """Класс-модель для взаимодействия с БД"""

    __tablename__ = "spimex_trading_results"

    id = Column(Integer, primary_key=True)
    exchange_product_id = Column(String(20))
    exchange_product_name = Column(String(200))
    oil_id = Column(String(10))
    delivery_basis_id = Column(String(10))
    delivery_basis_name = Column(String(100))
    delivery_type_id = Column(String(5))
    volume = Column(Integer)
    total = Column(Float)
    count = Column(Integer)
    date = Column(Date)
    created_on = Column(DateTime, default=datetime.now)
    # onupdate обновляет автоматически при любом изменении
    updated_on = Column(DateTime, default=datetime.now, onupdate=datetime.now)


def save_to_database(data: pd.DataFrame, date_trade: date):

    database_url = f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    engine = create_engine(database_url)  # Создаём подключение к БД

    if not database_exists(engine.url):  # Создаём БД, если ещё не существует
        create_database(engine.url)

    Base.metadata.create_all(engine)  # Создаём таблицу

    Session = sessionmaker(bind=engine)

    # Создаём сессию через менеджер контекста для автоматического закрытия
    with Session() as session:
        for _, row in data.iterrows():
            record = SpimexTradingResults(
                exchange_product_id=row["Код\nИнструмента"],
                exchange_product_name=str(row["Наименование\nИнструмента"]),
                oil_id=str(row["Код\nИнструмента"])[:4],
                delivery_basis_id=str(row["Код\nИнструмента"])[4:7],
                delivery_basis_name=str(row["Базис\nпоставки"]),
                delivery_type_id=str(row["Код\nИнструмента"])[-1],
                volume=int(row["Объем\nДоговоров\nв единицах\nизмерения"]),
                total=float(row["Обьем\nДоговоров,\nруб."]),
                count=int(row["Количество\nДоговоров,\nшт."]),
                date=date_trade,
            )
            session.add(record)  # Добавляем в БД
        session.commit()  # Сохраняем изменения


def main():
    download_bulletin(URL, "bulletin.xls")
    data, date_trade = parse_exel("bulletin.xls")
    save_to_database(data, date_trade)


if __name__ == "__main__":
    main()
