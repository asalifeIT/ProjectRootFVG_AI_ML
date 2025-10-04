1. Install MetaTrader 5 dan copy EAFVG_AI_News.mq5 ke Experts/.
2. Python 3.10+: pip install -r requirements.txt di folder python_engine/
3. Jalankan news/ML engine:
   python python_engine/news_ml_rest.py -- atau --
   python python_engine/generate_signals.py (periodek)
4. Pastikan EA membaca signal dari folder /signals atau via REST API.
5. Sinyal news/ML dapat diupdate by scheduler/task python agar sync dengan market/news event.

Schema
├── mql5/
├── Experts MT5/
├── python_engine/
│   ├── venv-fvg/          # <-- environment aktif & utama
│   ├── ...
├── signals/
├── requirements
├── README

==============================================================
├── mql5/
│   └── EAFVG_AI_News.mq5
├── Experts MT5/
│   └── (EA .mq5 asli untuk MT5, jika export/manual copy)
├── python_engine/
│   ├── news_ml_rest.py
│   ├── generate_signals.py
│   ├── ml_logic.py
│   ├── ml_model.pkl
│   └── requirements.txt
├── signals/
│   ├── news_signal.json
│   └── ml_signal.json
├── requirements
├── README

===========
/mql5/
    EAFVG_AI_News.mq5

/Experts_MT5/
    EAFVG_AI_News.mq5      # (copy ke folder experts MetaTrader 5 jika diperlukan, export .ex5 hasil compile)

/python_engine/
    news_ml_rest.py
    generate_signals.py
    ml_logic.py
    ml_model.pkl           # (pkl hasil training, optional)
/    requirements.txt

/signals/
    news_signal.json
    ml_signal.json

requirements
README

==================
# EA FVG Hybrid News + ML + Trailing Panel

## Struktur Folder
- /mql5/EAFVG_AI_News.mq5 → EA logic utama
- /python_engine/venv-fvg/ → environment python
- /python_engine/news_ml_rest.py → REST AI news/ML
- /python_engine/ml_logic.py → training/inference model ML
- /signals/news_signal.json → hasil event news (multi)
- /signals/ml_signal.json → score ML (multi-symbol if needed)
- /logs/ai_panel.log → log monitoring panel info (opsional)
- /README.md → dokumentasi teknis pipeline

## Workflow Integrasi
1. Jalankan Flask REST API (`python_engine/news_ml_rest.py`)
   - venv-fvg\Scripts\activate

2. Jalankan generate_signals/ml_logic untuk update file signals secara periodik/real-time.

3. EA membaca sinyal REST API: /news & /ml → parsing multi-event dan ML score → order/trailing/panel sesuai logic.
4. Panel Info EA menampilkan semua status FVG, news, ML, trailing, risk, P/L.

## Deployment
- MetaTrader: copy /mql5/*.mq5 ke Experts/ lalu compile di MetaEditor.
- Python: aktifkan venv, install dependencies, jalankan modul REST/news/ML sesuai skenario.

## Fitur Advanced
- Parsing multi-news, multi-symbol (array/JSON)
- Entry order by kombinasi ML score, news event, FVG logic
- Trailing SL by logic EA dan/atau output python
- Panel status AI/ML/news di chart (real time)
- Log status pipeline (instant monitoring, debugging)



