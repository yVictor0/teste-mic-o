"""Camada services: regras de negócio sobre adb, scrcpy e PulseAudio/PipeWire.

Não importa Qt. Os comandos externos são executados por um `runner` injetado
(`runner(program, args, callback, timeout_ms, env)`), o que permite testar tudo com um runner falso.
"""
