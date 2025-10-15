import json
import time
import threading
from datetime import datetime, timedelta, timezone
from flask import Flask
import vk_api
from vk_api.longpoll import VkEventType, VkLongPoll

# 🔑 Токен ВК (из настроек группы)
VK_TOKEN = "vk1.a.C-4N_b4EA1IGXdJKy1Tea43IXVvuISaFum-2kJt2E9OK5NEch5OmHFoYcrghsURnMisBJgajGG9999a19iYfeUWScIB68MwtD4qgrZLYjN__WN0AVInwHbXYplncUOuOFM2yIiqysWk6lnuO48uViKE_9nBH48punxVGaXqmUJ07fAiJgVQOn1zDx5U-wejmgWEbIF4w6aE_quj_B3sHsA"

# 👑 ID администратора (вставь свой id числом)
ADMIN_ID = 594839618

# 📂 Файлы данных
PREDICTIONS_FILE = "predictions.json"
SCORES_FILE = "scores.json"
STATE_FILE = "state.json"
SCHEDULE_FILE = "schedule.json"
USER_STATE_FILE = "user_state.json"

# 📅 Настройки
START_DATE = datetime(2025, 11, 9, tzinfo=timezone.utc)
TOTAL_EPISODES = 10

# 🔧 Инициализация VK API
vk_session = vk_api.VkApi(token=VK_TOKEN)
vk = vk_session.get_api()
longpoll = VkLongPoll(vk_session)


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------

def load_data(file, default):
    try:
        with open(file, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return default


def save_data(file, data):
    with open(file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_moscow_time():
    return datetime.now(timezone.utc) + timedelta(hours=3)


def get_current_episode():
    now = get_moscow_time()
    monday_after_start = START_DATE + timedelta(days=1)
    if now < monday_after_start:
        return 1
    weeks_passed = ((now - monday_after_start).days // 7) + 1
    return min(TOTAL_EPISODES, weeks_passed)


def is_predictions_open():
    state = load_data(STATE_FILE, {"open": False})
    return state.get("open", False)


def set_predictions_state(open_state: bool):
    save_data(STATE_FILE, {"open": open_state})


def send(user_id, text, keyboard=None):
    vk.messages.send(user_id=user_id, message=text, random_id=0, keyboard=keyboard)


def keyboard(buttons):
    import json
    rows = []
    for row in buttons:
        row_buttons = []
        for label in row:
            row_buttons.append({
                "action": {"type": "text", "label": label},
                "color": "primary"
            })
        rows.append(row_buttons)
    return json.dumps({"one_time": False, "buttons": rows}, ensure_ascii=False)


# ---------- СОСТОЯНИЕ ПОЛЬЗОВАТЕЛЕЙ ----------

def get_user_state(uid):
    state = load_data(USER_STATE_FILE, {})
    return state.get(str(uid))


def set_user_state(uid, data):
    state = load_data(USER_STATE_FILE, {})
    state[str(uid)] = data
    save_data(USER_STATE_FILE, state)


def clear_user_state(uid):
    state = load_data(USER_STATE_FILE, {})
    if str(uid) in state:
        del state[str(uid)]
        save_data(USER_STATE_FILE, state)


# ---------- ОСНОВНАЯ ЛОГИКА ----------

def handle_start(uid):
    clear_user_state(uid)
    btns = [["🎯 Сделать прогноз", "🏆 Таблица"], ["📅 Сколько серий осталось"]]
    if uid == ADMIN_ID:
        btns.append(["⚙️ Админ-панель"])
    send(uid, "🎯 Конкурс прогнозов «Аватар 4 сезон»", keyboard=keyboard(btns))


def handle_make_prediction(uid):
    if not is_predictions_open() and uid != ADMIN_ID:
        send(uid, "⛔ Прогнозы сейчас закрыты.")
        return

    current = get_current_episode()
    msg = "📅 Выбери выпуск для прогноза:\n\n"
    for i in range(1, TOTAL_EPISODES + 1):
        if i <= current:
            msg += f"📺 {i} выпуск\n"
        else:
            msg += f"🔒 {i} выпуск (ещё не открыт)\n"
    send(uid, msg)
    set_user_state(uid, {"state": "choose_episode"})


def handle_episode_choice(uid, text):
    try:
        ep = int(text.split()[0])
    except:
        send(uid, "❗ Укажи номер выпуска числом (например: 3)")
        return

    if ep < 1 or ep > TOTAL_EPISODES:
        send(uid, "❗ Такого выпуска нет.")
        return

    set_user_state(uid, {"state": "predicting", "episode": ep})
    send(uid, f"✏️ Введи прогноз для {ep}-го выпуска:\n"
              "• Кто 3 аватара попадут в номинацию?\n"
              "• Кто, по твоему мнению, вылетит?")


def handle_save_prediction(uid, text):
    state = get_user_state(uid)
    ep = state["episode"]
    if len(text.strip()) < 5:
        send(uid, "❗ Прогноз слишком короткий. Напиши подробнее.")
        return

    set_user_state(uid, {"state": "confirming", "episode": ep, "prediction": text.strip()})
    send(uid, f"📋 Твой прогноз на {ep}-й выпуск:\n\n{text}\n\nПодтверди: ✅ или ❌")


def handle_confirmation(uid, text):
    state = get_user_state(uid)
    if text == "✅":
        ep = state["episode"]
        pred = state["prediction"]

        preds = load_data(PREDICTIONS_FILE, {})
        user_name = f"VK_{uid}"
        preds.setdefault(user_name, {})[str(ep)] = pred
        save_data(PREDICTIONS_FILE, preds)
        clear_user_state(uid)
        send(uid, f"✅ Прогноз на {ep}-й выпуск сохранён!")
        handle_start(uid)
    elif text == "❌":
        clear_user_state(uid)
        send(uid, "❌ Прогноз отменён.")
        handle_start(uid)
    else:
        send(uid, "❗ Напиши ✅ для подтверждения или ❌ для отмены.")


def handle_table(uid):
    scores = load_data(SCORES_FILE, {})
    if not scores:
        send(uid, "📊 Таблица пуста.")
        return
    text = "🏆 Турнирная таблица:\n\n"
    for i, (user, pts) in enumerate(sorted(scores.items(), key=lambda x: x[1], reverse=True), 1):
        text += f"{i}. {user} — {pts} баллов\n"
    send(uid, text)


# ---------- АДМИН-ПАНЕЛЬ ----------

def handle_admin(uid, text):
    if uid != ADMIN_ID:
        return

    if text == "⚙️ Админ-панель":
        btns = [["📂 Прогнозы", "📈 Начислить баллы"],
                ["🟢 Открыть", "🔴 Закрыть"],
                ["📅 Назначить дату"], ["⬅️ Назад"]]
        send(uid, "⚙️ Админ-панель", keyboard=keyboard(btns))

    elif text == "🟢 Открыть":
        set_predictions_state(True)
        send(uid, "🟢 Прогнозы открыты.")

    elif text == "🔴 Закрыть":
        set_predictions_state(False)
        send(uid, "🔴 Прогнозы закрыты.")

    elif text == "📂 Прогнозы":
        preds = load_data(PREDICTIONS_FILE, {})
        if not preds:
            send(uid, "📁 Прогнозов нет.")
            return
        out = "📋 Прогнозы:\n\n"
        for user, eps in preds.items():
            out += f"{user}:\n"
            for ep, val in eps.items():
                out += f"  • {ep} выпуск — {val}\n"
            out += "\n"
        send(uid, out)

    elif text == "📈 Начислить баллы":
        send(uid, "⚙️ Введи: Имя баллы (через пробел)")
        set_user_state(uid, {"state": "adding_points"})

    elif text == "📅 Назначить дату":
        send(uid, "📅 Введи дату/время открытия в формате: 15.10.2025 18:00")
        set_user_state(uid, {"state": "set_schedule"})


def handle_points(uid, text):
    try:
        name, pts = text.rsplit(" ", 1)
        pts = int(pts)
    except:
        send(uid, "❗ Ошибка формата. Пример: Иван 15")
        return
    scores = load_data(SCORES_FILE, {})
    scores[name] = scores.get(name, 0) + pts
    save_data(SCORES_FILE, scores)
    send(uid, f"✅ Добавлено {pts} баллов для {name}")
    clear_user_state(uid)


def handle_schedule(uid, text):
    try:
        dt = datetime.strptime(text.strip(), "%d.%m.%Y %H:%M")
    except:
        send(uid, "❗ Неверный формат. Пример: 15.10.2025 18:00")
        return
    save_data(SCHEDULE_FILE, {"open_time": dt.strftime("%Y-%m-%d %H:%M")})
    send(uid, f"📅 Прогнозы автоматически откроются {text.strip()}")
    clear_user_state(uid)


# ---------- ОСНОВНОЙ ОБРАБОТЧИК ----------

def handle_message(uid, text):
    text = text.strip()
    state = get_user_state(uid)

    if text.lower() in ["/start", "меню", "⬅️ назад"]:
        handle_start(uid)
        return

    if state:
        if state.get("state") == "choose_episode":
            handle_episode_choice(uid, text)
        elif state.get("state") == "predicting":
            handle_save_prediction(uid, text)
        elif state.get("state") == "confirming":
            handle_confirmation(uid, text)
        elif state.get("state") == "adding_points" and uid == ADMIN_ID:
            handle_points(uid, text)
        elif state.get("state") == "set_schedule" and uid == ADMIN_ID:
            handle_schedule(uid, text)
        return

    if text == "🎯 Сделать прогноз":
        handle_make_prediction(uid)
    elif text == "🏆 Таблица":
        handle_table(uid)
    elif text == "📅 Сколько серий осталось":
        cur = get_current_episode()
        left = TOTAL_EPISODES - cur
        send(uid, f"📅 Сейчас {cur}-й выпуск. Осталось {left}/10.")
    elif text.startswith("⚙️") or text in ["📂 Прогнозы", "📈 Начислить баллы", "🟢 Открыть", "🔴 Закрыть", "📅 Назначить дату"]:
        handle_admin(uid, text)
    else:
        send(uid, "❓ Не понимаю. Напиши /start для меню.")


# ---------- ПЛАНИРОВЩИК ----------

def scheduler():
    while True:
        now = get_moscow_time()
        schedule = load_data(SCHEDULE_FILE, {})
        if "open_time" in schedule:
            open_time = datetime.strptime(schedule["open_time"], "%Y-%m-%d %H:%M")
            if now.replace(tzinfo=None) >= open_time and not is_predictions_open():
                set_predictions_state(True)
                print("🟢 Прогнозы открыты по расписанию.")
                schedule.pop("open_time")
                save_data(SCHEDULE_FILE, schedule)
        # Автоматическое закрытие в воскресенье 12:00
        if now.weekday() == 6 and now.hour == 12 and now.minute == 0:
            set_predictions_state(False)
            print("🔴 Прогнозы закрыты автоматически (вс 12:00).")
        time.sleep(60)


def run_scheduler():
    threading.Thread(target=scheduler, daemon=True).start()


# ---------- FLASK ДЛЯ RENDER ----------

app = Flask(__name__)

@app.route('/')
def home():
    return "VK Bot работает на Render!", 200


if __name__ == "__main__":
    import os
    print("🤖 VK Бот запущен через Flask и LongPoll ...")
    run_scheduler()

    port = int(os.environ.get('PORT', 5000))
    threading.Thread(target=lambda: app.run(host='0.0.0.0', port=port)).start()

    for event in longpoll.listen():
        if event.type == VkEventType.MESSAGE_NEW and event.to_me:
            handle_message(event.user_id, event.text.strip())
