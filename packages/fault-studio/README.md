# FaultStudio

Open `dist/showcase.html` for the local project showcase, or `dist/index.html` for the waveform workbench. Both pages work from disk. The replay uses captured ASIC RTL waveforms and includes play, pause, seek, numbered time in milliseconds, event zoom, and links to the verified receipts.

To enable a live verification call, start the loopback service in a Python environment with the pinned FaultDebug requirements installed.

```sh
python -m pip install -r packages/fault-debug/requirements.txt
python -B packages/fault-studio/serve.py --port 8766
```

Open `http://127.0.0.1:8766/` and select **重新驗證波形**. The service verifies the source VCD hash, calls the FaultDebug waveform CLI and checks the result against the verified snapshot. It exposes only the selected demo receipt paths and static files. The site can be regenerated from pinned evidence with `python -B packages/fault-studio/refresh_demo.py`.

The browser test covers desktop and mobile layouts, offline access, playback, zoom, navigation, verification against the local backend and 11 rejected requests. The full K6 workflow and final release checklist are tracked under UI01–UI06. [Edge QA receipt](../../evidence/k6-studio-demo-20261204T103127Z-b0835c40/receipt.json)
