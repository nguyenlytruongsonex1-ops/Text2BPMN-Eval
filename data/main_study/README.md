# Main Study Dataset (Independent of PET)

Thư mục này dành cho **tập dữ liệu chính độc lập** (`main_study.jsonl`), tách bạch hoàn toàn với 45 văn bản PET dùng trong giai đoạn chạy thử (`data/pilot_pet/`).

## Định dạng mỗi dòng trong `main_study.jsonl`
```json
{
  "process_id": "main_001",
  "dataset": "main_study",
  "source": "Kourani et al. (2025) / custom stratified",
  "stratum": "and_parallel",
  "text": "Natural language process description...",
  "reference_annotations": null,
  "complexity_features": {
    "F1_text_length_words": 45,
    "F2_num_activities": 6,
    "F3_num_gateways_xor_and": 2,
    "F4_num_unique_roles": 3,
    "F5_has_loop_cue": false,
    "F6_num_flow_relations": 8
  }
}
```

## Tầng phân bố cấu trúc khuyến nghị
1. `sequential` — Tuần tự cơ bản
2. `xor_branch` — Rẽ nhánh độc quyền (`XOR`)
3. `and_parallel` — Thực thi song song (`AND`)
4. `loop` — Vòng lặp và điều kiện thoát
5. `multi_role_complex` — Đa vai trò kết hợp nhiều cấu trúc
