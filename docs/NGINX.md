# Nginx для одного VPS

Сценарий для выделенного Debian или Ubuntu с systemd, Docker Compose и хостовым Nginx. Собирайте образ в CI. На VPS загрузите готовый образ и подготовьте базу по [инструкции выпуска](DEPLOYMENT.md). Бот для этого режима не нужен. Если вход через Telegram отключён, заранее настройте звонки по [инструкции входа](AUTH.md).

## Пока домена нет

Закройте входящие HTTP и HTTPS в сетевом экране провайдера до настройки. Не закрывайте текущий SSH-доступ. На чистом хосте установите пакеты и уберите только стандартную ссылку приветственной страницы дистрибутива, предварительно проверив её назначение.

```bash
sudo apt-get update
sudo apt-get install -y nginx certbot curl libdigest-sha-perl
if [ "$(readlink /etc/nginx/sites-enabled/default)" = /etc/nginx/sites-available/default ]; then
  sudo unlink /etc/nginx/sites-enabled/default
fi
sudo systemctl enable --now nginx
sudo deploy/nginx-site apply local
```

Команда управляет только файлом /etc/nginx/conf.d/clinic-flow.conf. При ошибке проверки конфигурации или перезагрузки возвращает прежний файл. Примеры рассчитаны на WEB_PORT=8148. При другом порте передавайте его также командам Nginx через sudo env WEB_PORT=... .

После подготовки базы, рабочей конфигурации и резервной копии выполните на VPS

```bash
deploy/clinic pwa check
deploy/clinic pwa up -d --no-build --wait --wait-timeout 180
curl -fsS http://127.0.0.1:8080/api/health
docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$(deploy/clinic pwa ps -q web)"
free -m
docker stats --no-stream
```

Сверьте адрес доверенного прокси с FORWARDED_ALLOW_IPS. При изменении пересоздайте web. На Mac открыть техническую проверку можно через туннель `ssh -N -L 8080:127.0.0.1:8080 clinic`, заменив clinic на SSH-профиль нового VPS. Откройте http://localhost:8080. Производственный вход и установку на телефоны проверяйте после настройки HTTPS.

## Когда появится домен

Укажите A-запись на публичный IPv4 VPS. Пример слушает IPv4. Не добавляйте AAAA без отдельной настройки IPv6. Откройте 80 и 443. На VPS из корня проекта замените адреса в примере и запустите

```bash
sudo deploy/enable-https app.example.org admin@example.org
sudo certbot renew --dry-run
```

При первом выпуске Certbot предложит принять условия. До получения сертификата доступен только путь проверки домена. При ошибке выпуска проверьте DNS и доступность порта 80. Для возврата к локальной проверке используйте `sudo deploy/nginx-site apply local`. После выпуска HTTPS заменяет локальный вход на 8080, HTTP перенаправляет на HTTPS. Оставьте 80 для продления. Таймер certbot.timer и хук deploy/reload-nginx обновляют сертификат и перечитывают конфигурацию. Перед включением Passkey задайте PASSKEY_ORIGIN с окончательным адресом.

## Проверка до выпуска

На локальном Docker с cgroup v2 и готовым образом запустите `CLINIC_IMAGE=clinic-flow:ТЕГ deploy/measure-idle`. Нужны postgres:16, nginx:stable-alpine и OpenSSL. Стенд использует пустую временную БД и фиктивные настройки S3. Проверяются локальный прокси, путь ACME, редирект и TLS с временным сертификатом. Одна строка замера показывает расход контейнера, расход за вычетом неактивного файлового кеша и отдельный максимум. Пики разных контейнеров могут приходиться на разные моменты. В замер не входят система хоста, демон Docker и резервное копирование.
