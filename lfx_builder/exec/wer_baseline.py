#!/usr/bin/env python3
"""WER базовой линии: 25 фраз корпуса -> edge-tts -> /stt -> нормализация -> WER."""
import asyncio
import json
import re
import subprocess
import unicodedata

PHRASES = [
    "Сколько комиссия за перевод денег на счёт в другой банк по номеру телефона",
    "Хочу открыть вклад на двенадцать месяцев по максимальной ставке",
    "Какой сейчас курс доллара",
    "Заблокируй потерянную карту и перевыпусти такую же",
    "На какую сумму нужно потратить чтобы обслуживание карты было бесплатным",
    "Переведи пять тысяч рублей Ивану Петровичу Сидорову",
    "Какое решение по моей заявке на кредит",
    "Выпиши выписку по операциям за последние три месяца",
    "Как настроить автоплатёж за мобильную связь",
    "Какой лимит на снятие наличных в банкомате в сутки",
    "Оформи заявку на кредитную карту с грейс периодом",
    "Поменяй пин код на зарплатной карте",
    "Сколько процентов начислится на сто тысяч рублей на полгода",
    "Подключи услугу уведомлений по операциям",
    "Где в приложении ипотечный калькулятор",
    "Закрой текущий счёт и выведи остаток",
    "Закажи дебетовую карту на сына которому четырнадцать лет",
    "Какая комиссия за денежный перевод в Беларусь",
    "Настрой ежемесячный автоперевод десяти процентов от зарплаты в накопления",
    "Распиши график платежей по ипотеке",
    "Почему отклонили платёж мерчанту",
    "Как получить справку из банка для визы",
    "Увеличь лимит по кредитной карте до трёхсот тысяч",
    "Оплати коммунальные услуги через приложение без комиссии",
    "Запиши меня на звонок с менеджером на завтра в десять",
]

NUM = {
    'один': '1', 'одна': '1', 'одного': '1', 'два': '2', 'двух': '2', 'три': '3', 'трёх': '3',
    'трех': '3', 'четыре': '4', 'пять': '5', 'пяти': '5', 'шесть': '6', 'семь': '7',
    'восемь': '8', 'девять': '9', 'десять': '10', 'десяти': '10', 'одиннадцать': '11',
    'двенадцать': '12', 'тринадцать': '13', 'четырнадцать': '14', 'пятнадцать': '15',
    'сто': '100', 'ста': '100', 'сот': '100', 'двести': '200', 'триста': '300',
    'трёхсот': '300', 'трехсот': '300', 'четыреста': '400', 'пятьсот': '500',
}

def norm(t: str) -> list[str]:
    t = unicodedata.normalize('NFC', t.lower())
    t = re.sub(r'[^\w\s]', ' ', t.replace('ё', 'е'))
    return [NUM.get(w, w) for w in t.split()]

def wer(ref: list[str], hyp: list[str]) -> float:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[len(hyp)] / max(len(ref), 1)

import urllib.request
def transcribe(path: str, key: str) -> str:
    import mimetypes, uuid
    boundary = uuid.uuid4().hex
    data = open(path, 'rb').read()
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\n'
            f'Content-Type: audio/mpeg\r\n\r\n').encode() + data + (
            f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\nsmall\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\nru\r\n'
            f'--{boundary}--\r\n').encode()
    req = urllib.request.Request('https://langflow2.sorokinonline.com/stt/v1/audio/transcriptions',
                                 data=body, headers={'Authorization': 'Bearer ' + key,
                                                     'Content-Type': f'multipart/form-data; boundary={boundary}'})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())['text']

def main():
    key = open('/home/sorokin/stt_api_key').read().strip()
    async def synth(i, text):
        import edge_tts
        await edge_tts.Communicate(text, 'ru-RU-SvetlanaNeural').save(f'/tmp/w{i}.mp3')
    async def all_synth():
        import edge_tts
        for i, p in enumerate(PHRASES):
            import os
            if os.path.exists(f'/tmp/w{i}.mp3'):
                continue
            for attempt in range(4):
                try:
                    await edge_tts.Communicate(p, 'ru-RU-SvetlanaNeural').save(f'/tmp/w{i}.mp3')
                    break
                except Exception:
                    await asyncio.sleep(2 + attempt * 3)
            await asyncio.sleep(0.4)
    asyncio.run(all_synth())
    total_r = total_h = total_w = 0
    rows = []
    for i, ref in enumerate(PHRASES):
        hyp = transcribe(f'/tmp/w{i}.mp3', key)
        r, h = norm(ref), norm(hyp)
        e = wer(r, h)
        ins = sum(1 for _ in ())  # noqa
        rows.append((i + 1, round(e * 100, 1), ref, hyp))
        total_w += len(r)
    avg = sum(r[1] for r in rows) / len(rows)
    for n, e, ref, hyp in rows:
        print(f'{n:02d} WER={e:5.1f}%  {hyp}')
        if e > 0:
            print(f'   ref: {ref}')
    print(f'СРЕДНЕЕ WER: {avg:.1f}%')

main()
