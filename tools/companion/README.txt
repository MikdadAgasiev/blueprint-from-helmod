BFH Worker 1.4.173 r17 for Windows x64 and Steam
For large automatic container plans with both limits set, Worker can retry disconnected inputs with higher priority and deeper search.
With both dimensions set, r17 tries a tighter layout for large container plans before the usual search.

Start Factorio - BFH Worker 173 from your desktop. Keep Steam running and Helmod enabled. Press Ctrl+B in Factorio. Worker uses the standard mods folder.

In multiplayer, the game first tries the requesting player's Worker, then the host's Worker, then the built-in generator. Start Factorio with the Worker shortcut on each PC that should provide calculations. Other players only need the matching mod set. The host can receive plan data, and Factorio synchronizes the result across peers. Use trusted multiplayer sessions. One generation job runs at a time.

Full instructions and troubleshooting:
https://github.com/MikdadAgasiev/blueprint-from-helmod/releases/tag/worker-v1.4.173-r17

﻿BFH Worker 1.4.173 r17 для Windows x64 и Steam
Если заданы оба размера, r17 сначала пробует плотную компоновку крупных схем с контейнерами.

Закройте игру, установите Worker и запустите «Factorio - BFH Worker 173». Нужны включённый Helmod и стандартная папка %APPDATA%\Factorio\mods. При первом запуске добавляется только blueprint-from-helmod_1.4.173.zip. Списки модов, настройки и сохранения общие с обычной игрой. Обновляйте Helmod как обычно в Factorio. Отдельная папка модов не создаётся.

Для игры без внешнего расчёта запускайте Steam обычным способом. Для сетевой игры у всех должна быть одна и та же версия мода. Если другая версия 1.4.173 уже установлена или найден более новый мод, Worker не перезапишет его.

На вкладке «Генерация» параметр «Потоки BFH Worker» задаёт верхний предел параллельных поисков. Доступны «Автоматически», 1, 2, 4, 6, 8, 12 и 16. Для крупных планов (от 12 рецептов или 250 машин) обычный автоматический режим сначала проверяет первый вариант. При успехе он сразу выдаёт чертёж. Ручной выбор нескольких потоков позволяет сравнить больше вариантов, но может увеличить время и потребление памяти. При дефиците памяти или ядер число потоков снижается. Без соединений используется один поток. Подробности поиска — bfh-request.log в script-output.

Откройте Ctrl+B и запустите генерацию. Внешний расчёт поддерживает одиночную и сетевую игру, разные поверхности, качество транспорта, контейнеры, ленточные балансировщики и режим без соединений. Тщательный поиск со связями может идти параллельно с обычным. Сначала расчёт выполняет Worker игрока, затем при необходимости Worker хоста, затем сама игра. Данные плана могут передаваться хосту.

Команда /bfh-cancel прекращает расчёт и выдачу чертежа. Отдельное фоновое приложение остаётся доступным в течение часа без запросов. При длительном отсутствии связи активный внешний расчёт завершается через 60 секунд.

Обмен через локальные UDP-порты 34198 и 41561. Используйте только доверенные моды. Последний запрос и журнал находятся в %APPDATA%\Factorio\script-output (bfh-request.json и bfh-worker.log).
Чтобы удалить приложение, закройте игру и Worker, удалите ярлык и папку %LOCALAPPDATA%\BFH-Worker-Preview173-r17. Архив мода 1.4.173 останется в обычной папке модов. Его можно удалить отдельно после закрытия игры.
