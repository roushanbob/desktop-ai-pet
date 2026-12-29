# Measuring Desktop AI Pet

Run `Benchmark-Windows.bat` after setup. For a shorter run in the project environment use `python benchmark.py --quick`. To compare modes, pass `--mode Gaming` or `--mode "Battery Saver"`. Results go to a timestamped JSON file in the project folder. Repeat each trial with the same CPU load, screen scaling and pet size.

The benchmark uses a temporary profile, the default Robo skin and the app's actual local voice preparation path. No cloud request, microphone recording, screenshot or global shortcut registration is needed. The offscreen Qt backend is useful for repeatability. Running on the desktop can give different CPU and memory values.

| Reading | Meaning |
|---|---|
| ui_only | UI with an empty profile, before voice preparation |
| idle | Default idle cost, including startup voice preparation on v4.1.0 |
| all_states | Eight animation states, with an explicit wake after sleep |
| idle_after_cycle | Idle sprite verified after the animation cycle |
| sleep and hidden | Separate measurements after animations slow or stop |
| voice_ready | Local microphone processing and Gemini libraries loaded, mic still off |
| extra_voice_prep_s | Extra time to prepare the local engine after the idle trial |

Compare the mean resident working set in MiB for each phase. The CPU fields report both a percentage of one logical core and a percentage of total logical capacity. Short Windows samples can vary considerably. The thread count excludes other processes. In particular, a temporary OCR worker only exists while reviewing images and for 25 seconds afterwards. First use of voice, chat or a spoken reminder loads more libraries. Hiding the pet does not unload the Python runtime or stop a conversation.

This test cannot measure game frame rates, battery life, microphone quality or cloud latency. For a real Gemini voice session use `Check-Voice-Delay.bat` after reading `READ-TIMINGS.txt`.
