import os
from dotenv import load_dotenv
import telebot
from telebot import types

import db
import qr_utils

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
DB_PATH = os.getenv("DB_PATH", "inventory.db").strip()

if not BOT_TOKEN or not BOT_USERNAME:
    raise RuntimeError("Проверьте, что в файле .env заполнены BOT_TOKEN и BOT_USERNAME")

db.init_db(DB_PATH)
bot = telebot.TeleBot(BOT_TOKEN)

user_drafts: dict[int, dict] = {}


def main_menu() -> types.ReplyKeyboardMarkup:
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("Список техники", "Добавить устройство")
    markup.row("Найти по номеру", "Выгрузить CSV")
    return markup


def format_card(device) -> str:
    return (
        f"Карточка оборудования: {device['inv_number']}\n"
        f"Тип / название: {device['name']}\n"
        f"Модель: {device['model']}\n"
        f"Серийный номер: {device['serial_number']}\n"
        f"Местоположение: {device['location']}\n"
        f"Ответственный: {device['employee_name']} ({device['employee_department']})"
    )


def card_keyboard(inv_number: str) -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton("Изменить кабинет", callback_data=f"edit_loc:{inv_number}"),
        types.InlineKeyboardButton("Сменить ответственного", callback_data=f"edit_emp:{inv_number}"),
    )
    markup.row(
        types.InlineKeyboardButton("Показать QR-код", callback_data=f"qr:{inv_number}"),
        types.InlineKeyboardButton("История изменений", callback_data=f"hist:{inv_number}"),
    )
    return markup


def send_device_card(chat_id: int, inv_number: str) -> None:
    device = db.get_device(DB_PATH, inv_number)
    if not device:
        bot.send_message(
            chat_id,
            f"Устройство с номером {inv_number} не найдено.",
            reply_markup=main_menu(),
        )
        return
    bot.send_message(
        chat_id,
        format_card(device),
        reply_markup=card_keyboard(device["inv_number"]),
    )


def send_device_qr(chat_id: int, inv_number: str) -> None:
    device = db.get_device(DB_PATH, inv_number)
    if not device:
        bot.send_message(chat_id, f"Устройство {inv_number} не найдено.")
        return
    qr_path = qr_utils.generate_device_qr(BOT_USERNAME, device["inv_number"])
    link = qr_utils.build_device_link(BOT_USERNAME, device["inv_number"])
    with open(qr_path, "rb") as photo:
        bot.send_photo(
            chat_id,
            photo,
            caption=f"QR-код для {device['inv_number']} ({device['name']} {device['model']})\n{link}",
        )


@bot.message_handler(commands=["start"])
def handle_start(message: types.Message) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        send_device_card(message.chat.id, parts[1].strip())
        return
    bot.send_message(
        message.chat.id,
        "Бот инвентаризации оборудования готов к работе. Выберите действие ниже:",
        reply_markup=main_menu(),
    )


@bot.message_handler(func=lambda m: m.text == "Список техники")
def handle_list(message: types.Message) -> None:
    devices = db.list_devices(DB_PATH)
    if not devices:
        bot.send_message(message.chat.id, "База пока пуста.", reply_markup=main_menu())
        return
    markup = types.InlineKeyboardMarkup()
    for row in devices:
        label = f"{row['inv_number']} — {row['name']} ({row['location']})"
        markup.add(types.InlineKeyboardButton(label, callback_data=f"open:{row['inv_number']}"))
    bot.send_message(
        message.chat.id,
        "Выберите устройство, чтобы открыть карточку:",
        reply_markup=markup,
    )


@bot.message_handler(func=lambda m: m.text == "Выгрузить CSV")
def handle_export_csv(message: types.Message) -> None:
    csv_path = db.export_devices_csv(DB_PATH)
    with open(csv_path, "rb") as doc:
        bot.send_document(
            message.chat.id,
            doc,
            caption="Актуальный реестр оборудования (CSV для Excel).",
        )


@bot.message_handler(func=lambda m: m.text == "Найти по номеру")
def handle_find_prompt(message: types.Message) -> None:
    msg = bot.send_message(
        message.chat.id,
        "Введите инвентарный номер (например, INV-0001):",
    )
    bot.register_next_step_handler(msg, handle_find_value)


def handle_find_value(message: types.Message) -> None:
    if not message.text:
        bot.send_message(message.chat.id, "Нужен текст номера, например INV-0001.", reply_markup=main_menu())
        return
    send_device_card(message.chat.id, message.text.strip())


@bot.message_handler(func=lambda m: m.text == "Добавить устройство")
def handle_add_start(message: types.Message) -> None:
    user_drafts[message.chat.id] = {}
    msg = bot.send_message(message.chat.id, "Шаг 1 из 5. Введите тип/название (например, Ноутбук):")
    bot.register_next_step_handler(msg, step_model)


def step_model(message: types.Message) -> None:
    user_drafts.setdefault(message.chat.id, {})["name"] = (message.text or "").strip()
    msg = bot.send_message(message.chat.id, "Шаг 2 из 5. Введите модель (например, ASUS ExpertBook):")
    bot.register_next_step_handler(msg, step_serial)


def step_serial(message: types.Message) -> None:
    user_drafts.setdefault(message.chat.id, {})["model"] = (message.text or "").strip()
    msg = bot.send_message(message.chat.id, "Шаг 3 из 5. Введите серийный номер:")
    bot.register_next_step_handler(msg, step_location)


def step_location(message: types.Message) -> None:
    user_drafts.setdefault(message.chat.id, {})["serial_number"] = (message.text or "").strip()
    msg = bot.send_message(message.chat.id, "Шаг 4 из 5. Введите местоположение (например, Кабинет 305):")
    bot.register_next_step_handler(msg, step_employee)


def step_employee(message: types.Message) -> None:
    user_drafts.setdefault(message.chat.id, {})["location"] = (message.text or "").strip()
    markup = types.InlineKeyboardMarkup()
    for emp in db.list_employees(DB_PATH):
        markup.add(
            types.InlineKeyboardButton(
                f"{emp['full_name']} ({emp['department']})",
                callback_data=f"pick_emp:{emp['id']}",
            )
        )
    bot.send_message(
        message.chat.id,
        "Шаг 5 из 5. Выберите ответственного сотрудника:",
        reply_markup=markup,
    )


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("pick_emp:"))
def handle_pick_employee(call: types.CallbackQuery) -> None:
    chat_id = call.message.chat.id
    draft = user_drafts.pop(chat_id, None)
    bot.answer_callback_query(call.id)
    if not draft:
        bot.send_message(chat_id, "Черновик устарел. Нажмите «Добавить устройство» заново.", reply_markup=main_menu())
        return
    emp_id = int(call.data.split(":", 1)[1])
    inv_number = db.add_device(
        DB_PATH,
        draft["name"],
        draft["model"],
        draft["serial_number"],
        draft["location"],
        emp_id,
    )
    bot.send_message(chat_id, f"Устройство сохранено под номером {inv_number}.", reply_markup=main_menu())
    send_device_card(chat_id, inv_number)
    send_device_qr(chat_id, inv_number)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("open:"))
def handle_open(call: types.CallbackQuery) -> None:
    inv_number = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)
    send_device_card(call.message.chat.id, inv_number)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("qr:"))
def handle_qr(call: types.CallbackQuery) -> None:
    inv_number = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)
    send_device_qr(call.message.chat.id, inv_number)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("hist:"))
def handle_history(call: types.CallbackQuery) -> None:
    inv_number = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)
    rows = db.get_device_history(DB_PATH, inv_number)
    if not rows:
        bot.send_message(call.message.chat.id, f"Для {inv_number} изменений пока не зафиксировано.")
        return
    lines = [f"История изменений {inv_number}:"]
    for row in rows:
        lines.append(
            f"- {row['changed_at']} | {row['field_name']}: {row['old_value']} -> {row['new_value']}"
        )
    bot.send_message(call.message.chat.id, "\n".join(lines))


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("edit_loc:"))
def handle_edit_loc(call: types.CallbackQuery) -> None:
    inv_number = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, f"Введите новое местоположение для {inv_number}:")
    bot.register_next_step_handler(msg, save_new_loc, inv_number)


def save_new_loc(message: types.Message, inv_number: str) -> None:
    new_loc = (message.text or "").strip()
    if not new_loc:
        bot.send_message(message.chat.id, "Местоположение не может быть пустым.", reply_markup=main_menu())
        return
    db.update_device_field(DB_PATH, inv_number, "location", new_loc)
    bot.send_message(message.chat.id, f"Местоположение {inv_number} обновлено.", reply_markup=main_menu())
    send_device_card(message.chat.id, inv_number)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("edit_emp:"))
def handle_edit_emp(call: types.CallbackQuery) -> None:
    inv_number = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)
    markup = types.InlineKeyboardMarkup()
    for emp in db.list_employees(DB_PATH):
        markup.add(
            types.InlineKeyboardButton(
                f"{emp['full_name']} ({emp['department']})",
                callback_data=f"set_emp:{inv_number}:{emp['id']}",
            )
        )
    bot.send_message(
        call.message.chat.id,
        f"Выберите нового ответственного для {inv_number}:",
        reply_markup=markup,
    )


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("set_emp:"))
def handle_set_emp(call: types.CallbackQuery) -> None:
    _, inv_number, emp_id_str = call.data.split(":", 2)
    db.update_device_field(DB_PATH, inv_number, "employee_id", int(emp_id_str))
    bot.answer_callback_query(call.id, "Ответственный обновлён")
    send_device_card(call.message.chat.id, inv_number)


if __name__ == "__main__":
    print("Бот запущен. Для остановки нажмите Ctrl+C.")
    bot.infinity_polling(skip_pending=True)
