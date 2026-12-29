# Desktop AI Pet UI benchmark

Run Benchmark-Windows.bat after setup. The offline UI benchmark uses an empty profile, cycles eight animation states and measures idle, sleep and hidden states. It writes a timestamped JSON in the project folder. Compare runs on the same machine and scaling level. CPU is reported as a percentage of one core and memory as MiB. These measurements do not measure Gemini response time or recognition quality.

Check-Voice-Delay.bat uses your actual Gemini voice session. See READ-TIMINGS.txt before using it.
