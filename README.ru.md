# Инфраструктура Proxmox с Terragrunt

[English](README.md) · [Infrastructure & Database Engineering Lab](https://github.com/stupnikovdaniil/infrastructure-lab)

Создание VM для личной лаборатории Proxmox с помощью Terraform, Terragrunt и Vault. Общий модуль клонирует cloud-init шаблоны, а структура каталогов определяет имена VM, расположение отдельных state и пути к общим секретам.

В репозитории 30 конфигураций VM для баз данных, Kubernetes и вспомогательных сервисов. Они описывают **создание виртуальных машин**. Установка Greenplum, PostgreSQL, Kubernetes, MinIO и других приложений внутри гостевых систем здесь не реализована.

## Архитектура

```mermaid
flowchart LR
    A[Каталог VM] --> B[Terragrunt common.hcl]
    Y[Ближайший vm-config.yaml] --> B
    M[vault-path.marker] --> B
    B --> T[Terraform VM module]
    V[Vault KV v2] --> T
    T --> P[Proxmox API]
    P --> C[Клонирование cloud-init шаблона]
    T --> S[Отдельный локальный state для VM]
```

| Компонент | Назначение |
| --- | --- |
| [live/common.hcl](live/common.hcl) | Вычисление путей и входных параметров, генерация провайдеров, настройка state |
| [modules/vm](modules/vm) | Клонирование VM, CPU, память, диски, сеть и cloud-init |
| `vm-config.yaml` | Несекретные настройки VM или группы |
| `vault-path.marker` | Выбор группы, использующей общие cloud-init реквизиты |
| [modules/vault](modules/vault) | Отдельный необязательный KV v2 reader; live-конфигурации его не вызывают |
| [tests](tests) | Локальные проверки outputs и конфигурации Terragrunt |

## Структура и вычисление путей

```text
live/
├── common.hcl
├── dev/
│   ├── gptest/               # VM для Greenplum
│   │   ├── vault-path.marker
│   │   ├── vm-config.yaml
│   │   ├── master/terragrunt.hcl
│   │   └── segment/{1,2}/terragrunt.hcl
│   ├── ha-postgres/          # Группы VM для БД и балансировщиков
│   ├── k8s/                 # Control, worker и balancer VM
│   ├── platform/            # Группы VM для MinIO и Spark
│   ├── guivm/
│   └── mattermost/
└── prod/jenkins-1/           # Название окружения в лаборатории
modules/
├── vm/
└── vault/
```

Для `live/dev/gptest/master` получаются следующие значения:

| Параметр | Значение |
| --- | --- |
| Имя VM | `gptest-master` |
| YAML-конфигурация | `live/dev/gptest/vm-config.yaml` |
| KV v2 mount | `secrets` |
| Имя секрета VM | `vm/dev/gptest` |
| Имя секрета Proxmox API | `vm/dev/proxmox` |
| State | `live/dev/states/gptest-master.tfstate` |

Ближайший `vault-path.marker` выбирает группу секретов. Размещайте его **ниже** `live/<окружение>/`, например в `live/dev/gptest/`. Marker в корне окружения текущим выражением не поддерживается. Если marker отсутствует, путь к секрету формируется из каталога самой VM.

Локальный `vm-config.yaml` имеет приоритет над ближайшим родительским файлом. **Файлы выбираются, а не объединяются**: локальный YAML должен содержать все обязательные поля. Необязательный `vm_name` в YAML меняет имя ресурса в Proxmox; имя state по-прежнему определяется каталогом. Для существующих VM сохраняйте стабильные пути и имена.

## Использование

### Требования

- Terraform CLI и Terragrunt. Локальные проверки выполнены с Terraform 1.16.3 и Terragrunt 0.77.22; другие версии здесь не проверялись.
- Доступный узел Proxmox, storage, bridge и готовый cloud-init VM template. Имена шаблонов в репозитории относятся к личной лаборатории.
- Vault с KV v2 mount `secrets`, необходимыми записями и токеном с нужными правами.
- Локальный туннель или сервис на `http://127.0.0.1:18200` — этот Vault endpoint сейчас задан в `live/common.hcl`.

Генерируемая конфигурация использует `telmate/proxmox` **3.0.1-rc8** и `hashicorp/vault` **>= 3.0.0**. Существующие lock-файлы VM фиксируют выбранные версии. Обновление провайдеров требует отдельной проверки; у ограничения Vault пока нет верхней границы.

### Настройка VM

Измените ближайший YAML под своё окружение. Пример:

```yaml
target_node: "pve"
template_name: "ubuntu-cloudinit-template"
vm_cores: 2
vm_memory: 4096
vm_disk_size: "20G"
vm_disk_storage: "local-lvm"
vm_net_bridge: "vmbr0"
vm_net_model: "virtio"
tags: "dev;app"
disks:
  - slot: scsi1
    size: 10G
```

Первые пять полей обязательны. Память указана в MiB. Слот `scsi0` занят системным диском, `ide2` — cloud-init. Дополнительным дискам задавайте уникальные слоты, исключая эти два. Storage дополнительных дисков совпадает с системным.

Создайте записи в Vault привычным способом управления секретами. Реальные значения не должны попадать в YAML или Git:

| Запись внутри `secrets` | Обязательные ключи |
| --- | --- |
| `vm/<окружение>/proxmox` | `api_url`, `username`, `password` |
| Вычисленный секрет VM/группы, например `vm/dev/gptest` | `cloudinit_user`, `cloudinit_password`, `ssh_public_key` |

`ssh_public_key` содержит публичный ключ. Статический адрес можно передать через Terraform input `ipconfig0` в `inputs` конкретной VM; по умолчанию используется `ip=dhcp`.

### Планирование одной VM

**Для существующих state сначала выполните [переход outputs](docs/security.ru.md), до первого plan с этой версией.**

Пример для Bash: ввод токена без записи значения в историю команд.

```bash
read -r -s -p 'Vault token: ' VAULT_TOKEN
printf '\n'
export VAULT_TOKEN
cd live/dev/gptest/master
terragrunt init
terragrunt plan
# После проверки плана:
terragrunt apply
unset VAULT_TOKEN
```

Запускайте изменения из каталога отдельной VM. Перед подтверждением проверяйте замену ресурсов, диски и сеть. VM-модуль возвращает `vm_name`, `vm_ip` и `vault_path`; реквизиты следует получать напрямую из Vault.

## Принятые решения и ограничения

- **State на каждую VM** ограничивает область отдельного apply. Backend локальный: здесь нет общего удалённого locking, автоматических резервных копий или командного workflow. Ограничьте доступ к state, делайте копии и исключите параллельные операции.
- **Имена и группы секретов из путей** сокращают повторение inputs. Переименование каталога может выбрать другой state и путь Vault; это не автоматическая миграция инфраструктуры.
- **Общие YAML без overlays** упрощают поиск настроек. Разные роли используют отдельные полные конфигурации.
- **Vault централизует реквизиты**, но Terraform сохраняет полученные значения в state. Sensitive outputs управляют отображением. Подробнее — в [руководстве по секретам и переходу](docs/security.ru.md).
- **Лабораторные настройки подключения:** проверка сертификата Proxmox отключена (`pm_tls_insecure = true`), Vault доступен по loopback HTTP. Для общего или удалённого окружения настройте доверенные TLS endpoints.
- Модуль игнорирует drift в `network` и `sshkeys`. Изменения этих полей не обновляют существующую VM через модуль; перед сменой сети или SSH-ключей пересмотрите lifecycle-правило.
- `modules/vm/templates/cloud-init.tpl` не используется. Активный модуль передаёт cloud-init параметры непосредственно провайдеру Proxmox.

## Проверки

```sh
terraform fmt -check -recursive modules migrations
python3 -m unittest discover -s tests -v
```

Для output-тестов нужны Python 3.10+ и Terraform. При наличии Terragrunt в `PATH` конфигурационный тест также рендерит все 30 VM с фиктивным токеном, проверяет inputs и уникальность state. Для бинарного файла вне `PATH` задайте `TERRAGRUNT_BIN`. Если нужного CLI нет, соответствующие тесты пропускаются — проверяйте итоговый отчёт.

Эти проверки не создают VM, не авторизуются в Vault и не подтверждают совместимость провайдеров с API. Развёртывание в действующем Proxmox в рамках этого ревью не выполнялось.
