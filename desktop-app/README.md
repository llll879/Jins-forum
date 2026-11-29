# BAZAR для Windows

Электрон-оболочка: окно, которое открывает `<SERVER_URL>/forum`. Звонки, камера, микрофон и уведомления разрешены только для вашего сервера.

## Сборка через GitHub Actions
1. Репозиторий → Settings → Secrets and variables → Actions → вкладка **Variables** → `FORUM_URL` = `https://ваш-форум.onrender.com`.
2. Actions → **Build Windows EXE** → Run workflow (адрес можно ввести прямо там).
3. Через несколько минут внизу страницы запуска, в **Artifacts**, будет `bazar-windows`: установщик `BAZAR-Setup-*.exe` и портативный `BAZAR-Portable-*.exe`.
4. Для публикации в Releases: создайте тег `desktop-v1.0.0`.

## Локально (на Windows)
```
cd desktop-app
npm install
set SERVER_URL=https://ваш-форум.onrender.com
npm run config
npm start        # запуск для проверки
npm run dist     # сборка в dist/
```

Без подписи кода Windows SmartScreen предупредит об «неизвестном издателе»: «Подробнее → Выполнить в любом случае».
