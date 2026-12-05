# Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN

Repository lưu trữ **báo cáo định dạng IEEE, trang lồng giới thiệu A4, kết quả thực nghiệm đầy đủ trên 45 văn bản PET v1.1 và mã nguồn tái lập hoàn chỉnh** (thuần Python 3.9+, không cần cài đặt thư viện ngoài).

---

## 1. Kiểm tra Tái lập Nhanh (1 Lệnh — Không cần API Key)

Bất kỳ người đánh giá (reviewer) nào cũng có thể kiểm chứng ngay toàn bộ unit test, checksum dữ liệu PET, tính toàn vẹn **SHA-256 cố định điểm** và tái tạo toàn bộ bảng thống kê RQ1.1–RQ1.3 ngoại tuyến:

```bash
python3 -m src.verify_reproducibility
```

> Yêu cầu duy nhất: **Python 3.9+** (không cần `pip install`).

---

## 2. Sản phẩm Xuất bản Chính (`publications/` & `results/`)

| Tài liệu | Mô tả | Đường dẫn |
| :--- | :--- | :--- |
| **Trang lồng giới thiệu (1 trang A4)** | Giới thiệu ngắn gọn (~60%) + Sơ đồ kiến trúc chống thiên lệch (~40%) | `publications/Trang_long_Gioi_thieu_A4.pdf` |
| **Báo cáo chính định dạng IEEE (2 cột)** | Toàn văn bài báo tích hợp kết quả thực nghiệm `N = 45` PET (≤ 8 trang) | `publications/Bao_cao_IEEE_Text2BPMN.pdf` |
| **Bảng số liệu thực nghiệm đầy đủ** | 5 trang A4: Hồ sơ năng lực, Ngưỡng 9B/27B, Phân bố lỗi & Phụ lục 45 văn bản | `results/pilot_pet/reports/bang_so_lieu_thuc_nghiem_pilot45.pdf` |
| **Sổ tay quy ước thuật ngữ** | Tiêu đề chốt, 5 điểm neo tinh thần và 7 quy ước thuật ngữ xuyên suốt | `so_tay_thuat_ngu.md` |

---

## 3. Cấu trúc Thư mục

```text
Text2BPMN/
├── README.md                     # Hướng dẫn chạy nhanh & tái lập cho reviewer
├── .env.example                  # Mẫu biến môi trường (KHÔNG chứa API key thật)
├── requirements.txt              # Thuần Python 3.9+ standard library
├── so_tay_thuat_ngu.md           # Sổ tay thuật ngữ & ràng buộc diễn đạt
├── 01_trang_long_gioi_thieu.md   # Bản nguồn Markdown trang lồng A4
├── 02_bao_cao_ieee_draft.md      # Bản nguồn Markdown báo cáo IEEE đầy đủ
├── publications/                 # PDF xuất bản chính thức (IEEE + Trang lồng A4)
├── configs/
│   ├── experiment_config.json    # Model Registry cố định (model IDs, tham số, ngưỡng)
│   └── ir_schema.json            # Lược đồ JSON Schema cho Cấu trúc JSON trung gian (IR)
├── prompts/
│   ├── ir_generation_v1.txt      # Prompt zero-shot có ràng buộc đồ thị (dùng chung 9B & 27B)
│   └── llm_judge_rubric_v1.txt   # Rubric 1–5 cố định cho mô hình chấm điểm ẩn danh
├── data/
│   ├── pilot_pet/                # 45 văn bản PET v1.1 (raw + processed JSONL + manifest SHA-256)
│   └── main_study/               # Khung sẵn cho tập chính độc lập
├── src/
│   ├── verify_reproducibility.py # Kiểm tra 1 lệnh ngoại tuyến cho reviewer
│   ├── prepare_pet.py            # Chuẩn hóa 45 văn bản PET v1.1 & trích đặc trưng F1–F6
│   ├── ir_validator.py           # Kiểm tra bằng mã trực tiếp trên JSON IR (Q1, Q2, Q4)
│   ├── ir_to_bpmn.py             # Mô-đun dịch xác định JSON IR -> BPMN 2.0 XML (kiểm thử độc lập)
│   ├── openrouter_client.py      # Client gọi OpenRouter lưu đầy đủ raw, usage, cost, latency
│   ├── run_generation.py         # Sinh JSON IR độc lập cho Qwen3.5-9B & Qwen3.5-27B (--workers)
│   ├── run_blind_judge.py        # 3 bước: score (ẩn danh) -> lock (cố định SHA-256) -> diff (khoanh vùng)
│   ├── analyze_results.py        # Tính RQ1.1–RQ1.3 (Spearman, 95% CI, đa cộng tuyến, CE1–CE8)
│   ├── export_results_pdf.py     # Xuất PDF bảng số liệu thực nghiệm 5 trang A4
│   └── build_publications.py     # Xuất PDF Trang lồng A4 + Báo cáo chuẩn IEEE 2 cột
├── results/pilot_pet/            # Kết quả đầy đủ N=45 (generations, blind_eval, diff_audit, reports)
└── tests/test_pipeline.py        # 7 unit tests (Q1/Q2 JSON IR, dịch BPMN XML, Spearman)
```

---

## 4. Cấu hình Mô hình Cố định (`configs/experiment_config.json`)

| Vai trò | Model ID (OpenRouter) | Tham số cố định |
| :--- | :--- | :--- |
| **Mô hình nhỏ (chính)** | `qwen/qwen3.5-9b` | `temperature=0.2`, `top_p=0.9`, `repetition_penalty=1.05`, `seed=42`, `reasoning=false`, `max_tokens=8192` |
| **Đối chứng cùng họ** | `qwen/qwen3.5-27b` | Giống hệt `qwen/qwen3.5-9b` |
| **Mô hình chấm điểm ẩn danh** | `google/gemini-3.8-flash` | `reasoning.effort="medium"`, `temperature=0.0`, `seed=42`, `max_tokens=24000` |

> **Tách biệt mối quan tâm:** Khung đánh giá chấm trực tiếp trên **cấu trúc JSON trung gian (IR)** (`Q1–Q5`). Bộ dịch xác định `JSON IR → BPMN 2.0 XML` ([src/ir_to_bpmn.py](src/ir_to_bpmn.py)) được kiểm chứng độc lập bằng `unittest` ([tests/test_pipeline.py](tests/test_pipeline.py)).

---

## 5. Hướng dẫn Chạy lại Toàn bộ Thực nghiệm từ Đầu (Có API Key)

```bash
# 1) Cấu hình OpenRouter API key (file .env nằm trong .gitignore)
cp .env.example .env
# Mở .env và điền OPENROUTER_API_KEY=...

# 2) Chuẩn hóa 45 văn bản PET v1.1 (dùng dữ liệu raw có sẵn hoặc tải từ GitHub)
python3 -m src.prepare_pet

# 3) Sinh cấu trúc JSON trung gian (IR) cho cả 9B và 27B (hỗ trợ --limit 3 để chạy thử)
python3 -m src.run_generation --dataset pilot_pet --workers 6

# 4) Chấm 5 chiều ẩn danh -> Cố định điểm SHA-256 -> Mở tên khoanh vùng khác biệt
python3 -m src.run_blind_judge --dataset pilot_pet --stage score --workers 6
python3 -m src.run_blind_judge --dataset pilot_pet --stage lock
python3 -m src.run_blind_judge --dataset pilot_pet --stage diff

# (Tùy chọn) Kiểm tra độ ổn định nội bộ của mô hình chấm điểm ẩn danh:
python3 -m src.run_blind_judge --dataset pilot_pet --stage score --stability-check --workers 4

# 5) Tổng hợp bảng kết quả & xuất các file PDF (cần Google Chrome cho bước in PDF)
python3 -m src.analyze_results --dataset pilot_pet
python3 -m src.export_results_pdf
python3 -m src.build_publications
```
