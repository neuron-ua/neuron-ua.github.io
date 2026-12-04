# Нейрон UA — сайт

Сайт-зеркало Telegram-канала [@neuron_ua](https://t.me/neuron_ua): каждый опубликованный пост получает свою страницу для Google.

- `build.py` забирает посты с `t.me/s/neuron_ua`, хранит их в `posts.json` и собирает сайт в `_site/`.
- `.github/workflows/site.yml` запускает это каждые 3 часа и выкладывает на GitHub Pages.
- Настройки (адрес, тексты): `config.json`. Оформление: `static/style.css`.
- Локально: `py -3 build.py`, потом `py -3 serve.py` → http://localhost:8777/neuron-ua-site/
