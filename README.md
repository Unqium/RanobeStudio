# Ranobe Studio

[Инструкция на русском](README_RU.md) · [Источники фотографий](ART.md)

Для сборки под Windows с Python 3.14 запустите в PowerShell `./build.ps1`. Скрипт проверит код и соберёт `dist/RanobeStudio.exe`.

[Скачать последнюю версию для Windows](https://github.com/Unqium/RanobeStudio/releases/latest/download/RanobeStudio.exe) · [Все выпуски](https://github.com/Unqium/RanobeStudio/releases)

## Выпуск обновления

Обновите VERSION в studio.py и добавьте заметки в changes/vX.Y.Z.md. Отправьте изменения в main и тег vX.Y.Z на тот же коммит. GitHub Actions проверит версию, запустит тесты на Windows, соберёт EXE и опубликует его после успешной самопроверки.
