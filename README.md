# Доска заказов

Доска производственных заказов: колонки, карточки, роли и стрелки с условиями. Мелкий заказ идёт сразу в производство, крупный — через бюджет и две подписи.

Сотрудники открывают одну страницу по IP сервера в локальной сети. Пароль у всех демо-входов — `demo`.

| Логин | Кто |
| --- | --- |
| `warehouse` | Склад |
| `plant_director` | Директор завода |
| `director` | Директор |
| `worker` | Работник |
| `accountant` | Бухгалтер |
| `admin` | Администратор, правит правила |

## Запуск на сервере в офисе

На сервере нужен [Docker](https://docs.docker.com/engine/install/) с командой `docker compose`.

Скопируйте папку проекта на сервер или скачайте репозиторий:

```bash
git clone https://github.com/Robert0-F/doska.git
cd doska
docker compose up -d --build
```

Первый запуск скачивает образы и собирает страницу. Это несколько минут. Дальше доска поднимается сама, вместе с демо-заводом.

Узнайте IP сервера в локальной сети:

```bash
hostname -I
```

На Windows:

```bat
ipconfig
```

Нужна строка IPv4 вида `192.168.0.25` или `10.0.0.25`. С любого компьютера в той же сети откройте:

```text
http://192.168.0.25
```

Подставьте свой IP. Если порт 80 уже занят, перед запуском задайте другой:

```bash
DOSKA_PORT=8080 docker compose up -d --build
```

Тогда адрес будет `http://192.168.0.25:8080`.

Если страница с другого компьютера не открывается, разрешите этот порт в брандмауэре сервера для частной сети. На Linux с включённым ufw:

```bash
sudo ufw allow 80/tcp
```

На Windows от имени администратора:

```powershell
New-NetFirewallRule -DisplayName "Doska" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow -Profile Private
```

## Обычные команды

Остановить, данные заказов сохранить:

```bash
docker compose down
```

Запустить снова:

```bash
docker compose up -d
```

Вернуть демо-завод к исходному виду (текущие переносы на доске сотрутся):

```bash
docker compose exec api python manage.py seed_demo
```

Стереть доску вместе с базой:

```bash
docker compose down -v
```

Логи, если страница не открывается:

```bash
docker compose logs -f
```
