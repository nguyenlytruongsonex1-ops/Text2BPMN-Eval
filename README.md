# Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN

Repository lưu trữ **báo cáo nghiên cứu, giao thức thực nghiệm và mã nguồn tái lập hoàn chỉnh** cho khung đánh giá độ đúng ngữ nghĩa và hành vi của mô hình ngôn ngữ nhỏ (**Qwen3.5-9B**) đối chứng cùng họ (**Qwen3.5-27B**) trong bài toán **Text-to-BPMN**.

---

## 1. Cấu trúc Thư mục (Dành cho Reviewer)

```text
Text2BPMN/
├── README.md                     # Hướng dẫn cài đặt & tái lập toàn bộ thực nghiệm
├── .env.example                  # Mẫu biến môi trường (KHÔNG chứa API key thật)
├── requirements.txt              # Dùng thuần Python 3.9+ standard library
├── so_tay_thuat_ngu.md           # Sổ tay thuật ngữ & ràng buộc diễn đạt xuyên suốt
├── 01_trang_long_gioi_thieu.md   # Trang lồng 1 trang A4 giới thiệu nghiên cứu
├── 02_bao_cao_ieee_draft.md      # Bản nháp báo cáo chính định dạng IEEE
├── configs/
│   ├── experiment_config.json    # Model Registry cố định (model IDs, tham số, ngưỡng)
│   └── ir_schema.json            # Lược đồ JSON Schema cho Cấu trúc JSON trung gian (IR)
├── prompts/
│   ├── ir_generation_v1.txt      # Prompt BPMN tổng quát (dùng chung cho 9B và 27B)
│   └── llm_judge_rubric_v1.txt   # Rubric 1–5 cố định cho mô hình chấm điểm ẩn danh
├── data/
│   ├── pilot_pet/                # 45 văn bản PET có chú giải (giai đoạn chạy thử)
│   └── main_study/               # Tập chính độc lập (phân tầng cấu trúc)
├── src/
│   ├── config_loader.py          # Đọc cấu hình & sinh dấu vân tay SHA-256 giao thức
│   ├── openrouter_client.py      # Client gọi OpenRouter (ghi đầy đủ usage, latency, reasoning)
│   ├── prepare_pet.py            # Tải 45 văn bản PET từ HuggingFace & trích đặc trưng F1–F6
│   ├── ir_to_bpmn.py             # Ánh xạ xác định JSON IR -> BPMN 2.0 XML
│   ├── ir_validator.py           # Kiểm tra tự động bằng mã: Q1, Q2 và Q4 proxies
│   ├── run_generation.py         # Sinh JSON IR độc lập cho Qwen3.5-9B và Qwen3.5-27B
│   ├── run_blind_judge.py        # 3 bước chống thiên lệch: Ẩn danh -> Cố định điểm (SHA-256) -> Khoanh vùng khác biệt
│   └── analyze_results.py        # Thống kê RQ1.1–RQ1.3 (Spearman, đa cộng tuyến, CE1–CE8, Good IR)
├── results/
│   ├── pilot_pet/                # generations/, blind_eval/, diff_audit/, reports/
│   └── main_study/               # Tách bạch hoàn toàn với giai đoạn chạy thử
└── tests/
    └── test_pipeline.py          # Unit tests kiểm chứng Q1, Q2, BPMN XML và Spearman
```

---

## 2. Cấu hình Mô hình Cố định (`configs/experiment_config.json`)

| Vai trò | Model ID (OpenRouter) | Tham số cố định |
| :--- | :--- | :--- |
| **Mô hình nhỏ (chính)** | `qwen/qwen3.5-9b` | `temperature=0.2`, `top_p=0.9`, `repetition_penalty=1.05`, `seed=42`, `reasoning=false`, `max_tokens=8192`, không tinh chỉnh |
| **Đối chứng cùng họ** | `qwen/qwen3.5-27b` | Giống hệt `qwen/qwen3.5-9b` |
| **Mô hình chấm điểm ẩn danh** | `google/gemini-3.8-flash` | `reasoning.effort="medium"`, `temperature=0.0`, `seed=42`, `max_tokens=24000` |

> **Tách biệt mối quan tâm:** Khung đánh giá chấm trực tiếp trên **cấu trúc JSON trung gian (IR)** (`Q1–Q5`). Bộ chuyển đổi xác định `JSON IR → BPMN 2.0 XML` ([src/ir_to_bpmn.py](src/ir_to_bpmn.py)) là mô-đun mã độc lập được kiểm chứng riêng bằng `unittest` ([tests/test_pipeline.py](tests/test_pipeline.py)).

---

## 3. Hướng dẫn Tái lập Thực nghiệm (Từng bước)

### Bước 0: Cài đặt môi trường & kiểm thử đơn vị
```bash
cp .env.example .env
# Điền OPENROUTER_API_KEY của bạn vào .env (file này đã nằm trong .gitignore)

python3 -m unittest discover -s tests -v
```

### Bước 1: Tải và chuẩn hóa 45 văn bản PET có chú giải (Pilot Study)
```bash
PYTHONPATH=. python3 src/prepare_pet.py
```
Đầu ra: `data/pilot_pet/pet_45_processed.jsonl` và `data/pilot_pet/manifest.json` (kèm checksum SHA-256 và thống kê đặc trưng `F1–F6`).

### Bước 2: Sinh cấu trúc JSON trung gian (IR) độc lập cho 9B và 27B
```bash
# Chạy thử nhanh trên 3 văn bản đầu tiên để kiểm tra kết nối:
PYTHONPATH=. python3 src/run_generation.py --dataset pilot_pet --limit 3

# Chạy đầy đủ trên cả 45 văn bản PET (hỗ trợ tự động tiếp tục nếu ngắt quãng):
PYTHONPATH=. python3 src/run_generation.py --dataset pilot_pet
```
Mọi đầu ra nguyên trạng (kể cả lỗi cú pháp nếu có), file `.bpmn` và kết quả kiểm tra mã `Q1`, `Q2`, `Q4` được lưu tại `results/pilot_pet/generations/`.

### Bước 3: Giao thức Chấm Ẩn danh → Cố định Điểm → Khoanh vùng Khác biệt
```bash
# [3.1] Ẩn danh thành Mẫu A / Mẫu B và chấm 5 chiều độc lập:
PYTHONPATH=. python3 src/run_blind_judge.py --dataset pilot_pet --stage score

# (Tùy chọn) Kiểm tra độ ổn định nội bộ của mô hình chấm điểm ẩn danh:
PYTHONPATH=. python3 src/run_blind_judge.py --dataset pilot_pet --stage score --stability-check

# [3.2] Cố định điểm (đóng băng kết quả & sinh mã kiểm toàn vẹn SHA-256):
PYTHONPATH=. python3 src/run_blind_judge.py --dataset pilot_pet --stage lock

# [3.3] Xác minh SHA-256 -> Mở tên 9B vs 27B -> Khoanh vùng khác biệt & xuất phiếu kiểm tra chéo thủ công:
PYTHONPATH=. python3 src/run_blind_judge.py --dataset pilot_pet --stage diff
```

### Bước 4: Tổng hợp số liệu cho Báo cáo (RQ1.1 – RQ1.3)
```bash
PYTHONPATH=. python3 src/analyze_results.py --dataset pilot_pet
```
Xuất ra `results/pilot_pet/reports/rq1_summary.md`, `rq1_summary.json` và `evaluation_scores_table.csv` để đối chiếu và đưa vào mục Thực nghiệm của báo cáo IEEE.
