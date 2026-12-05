# Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN
### *Mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?*

---

<!-- KHỐI TRÊN (~60% TRANG A4): GIỚI THIỆU ĐƠN GIẢN, LIỀN MẠCH -->

Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức phải cân nhắc chất lượng và chi phí. Mô hình lớn thường cần nhiều bộ nhớ GPU và tài nguyên tính toán hơn. **Mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?**

Đề tài khảo sát câu hỏi này qua bài toán chuyển đổi văn bản thành mô hình quy trình chuẩn BPMN (**Text-to-BPMN**). Chẳng hạn, văn bản yêu cầu kiểm tra giấy tờ và lệ phí song song trước khi phê duyệt. Sơ đồ có thể nhận diện đúng hai bước và hợp lệ về kỹ thuật nhưng vẫn sai hành vi nếu xếp chúng nối tiếp.

Khung đánh giá dùng **Qwen3.5-9B** làm đối tượng chính và **Qwen3.5-27B** làm đối chứng cùng họ. Cả hai chạy không tinh chỉnh, dùng cùng văn bản và cấu hình, rồi sinh **cấu trúc JSON trung gian (IR)** có dẫn chứng nguồn. Khung xét năm chiều gồm tính hợp lệ kỹ thuật, cú pháp, ngữ nghĩa, tính dễ đọc – dễ hiểu (*Pragmatic*) và hành vi. Hai kết quả chính là **độ đúng ngữ nghĩa** và **độ đúng hành vi theo văn bản**, được đánh giá bằng mã, đối chiếu văn bản hoặc chú giải, và **mô hình chấm điểm ẩn danh (LLM Judge)** theo rubric.

Để chống thiên lệch, hai JSON IR được che tên mô hình và **chấm 5 chiều độc lập**, sau đó **cố định điểm**. Chỉ sau khi cố định điểm, JSON IR của 27B mới được đối chiếu với 9B để **khoanh vùng khác biệt cần xác minh** bằng văn bản nguồn và rubric.

Khung được chạy thử trên **45 văn bản PET có chú giải** trước khi áp dụng cho **tập chính độc lập**. Kết quả cho thấy 9B xử lý tuần tự, `XOR`, `AND`, vòng lặp và đa vai trò đến đâu, chất lượng thay đổi thế nào theo độ phức tạp và lỗi nào thường gặp. Đây là **căn cứ về chất lượng để lựa chọn mô hình triển khai nội bộ**.

---

<!-- KHỐI DƯỚI (~40% TRANG A4): KIẾN TRÚC KHUNG ĐÁNH GIÁ & CƠ CHẾ CHỐNG THIÊN LỆCH -->

## Khung Đánh giá & Cơ chế Chống Thiên lệch

```text
                      Văn bản quy trình đầu vào
                 (cùng prompt, cùng cấu hình, không tinh chỉnh)
                         ┌──────────────────┐
                         ▼                  ▼
                   Qwen3.5-9B          Qwen3.5-27B
                (Đối tượng chính)   (Đối chứng cùng họ)
                         │                  │
                         ▼                  ▼
                 JSON IR (9B)         JSON IR (27B)     ← Kèm dẫn chứng nguồn
                         └────────┬─────────┘
                                  ▼
           [1] ẨN DANH ──► Che tên thành Mẫu A / Mẫu B
                                  │
                     ┌────────────┴────────────┐
                     ▼                         ▼
         Chấm 5 chiều độc lập (A)   Chấm 5 chiều độc lập (B)
         (Mã + Văn bản/Chú giải + Mô hình chấm điểm ẩn danh theo rubric)
         Trọng tâm: Độ đúng Ngữ nghĩa (Q3) & Độ đúng Hành vi (Q5)
                     └────────────┬────────────┘
                                  ▼
           [2] CỐ ĐỊNH ĐIỂM ──► Lưu điểm & mã lỗi riêng (không sửa lại)
                                  │
                                  ▼
           [3] MỞ TÊN & KHOANH VÙNG KHÁC BIỆT (9B vs 27B)
               Dùng 27B chỉ ra chỗ khác nhau ──► Xác minh bằng văn bản nguồn & rubric
```

* **Một lần chấm 5 chiều duy nhất:** Cả 9B và 27B đều được chấm độc lập trong trạng thái ẩn danh để tránh thiên lệch quy mô và tạo mốc đối chứng công bằng.
* **Vai trò thực sự của 27B:** Không phải đáp án chuẩn tuyệt đối; chỉ hỗ trợ khoanh vùng khác biệt **sau khi đã cố định điểm** để giải thích lỗi (`CE1–CE8`) hoặc ghi nhận **chưa đủ căn cứ kết luận (`Uncertain`)**.
