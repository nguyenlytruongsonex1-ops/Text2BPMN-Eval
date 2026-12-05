# Sổ tay Quy ước Thuật ngữ & Tinh thần Nghiên cứu

> Tài liệu neo xuyên suốt cho **Giai đoạn 1 (Báo cáo IEEE + Trang lồng 1 trang)** và **Giai đoạn 2 (Đề cương & Giao thức Thực nghiệm)**.

---

## 1. Tiêu đề đã chốt

* **Báo cáo chính (định dạng IEEE):**
  * **Tiêu đề tiếng Việt:** Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN
  * **Tiêu đề tiếng Anh:** Building an Evaluation Framework for Small Language Models in Text-to-BPMN Generation
  * **Tiêu đề phụ:** Giao thức Đánh giá Độ đúng Ngữ nghĩa và Hành vi trên Cặp Mô hình Qwen3.5-9B / Qwen3.5-27B
* **Trang lồng 1 trang (Giới thiệu riêng):**
  * **Tiêu đề chính:** Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN
  * **Phụ đề:** Mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?

---

## 2. Tinh thần cốt lõi (5 điểm neo)

1. **Bối cảnh thực tiễn:** Tự triển khai mô hình ngôn ngữ xử lý tài liệu nội bộ phải cân nhắc chất lượng và chi phí (bộ nhớ GPU, tài nguyên tính toán). Câu hỏi trung tâm: *"Mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?"*
2. **Minh họa trực quan ngay bản chất bài toán:** Kiểm tra giấy tờ và lệ phí **song song** trước khi phê duyệt — sơ đồ xếp nối tiếp vẫn có thể đủ 2 bước và hợp lệ về kỹ thuật nhưng **sai hành vi**.
3. **Thiết kế đối chứng cùng họ, không tinh chỉnh:** `Qwen3.5-9B` (chính) và `Qwen3.5-27B` (đối chứng cùng họ), dùng cùng văn bản và cấu hình, sinh cấu trúc JSON trung gian (IR) có dẫn chứng nguồn.
4. **Cơ chế chống thiên lệch:** Chấm riêng, ẩn danh → **cố định điểm** → sau khi cố định điểm, IR của 27B chỉ giúp **khoanh vùng khác biệt cần xác minh** bằng văn bản nguồn và rubric (không xem 27B là đáp án chuẩn tuyệt đối, không sửa điểm đã cố định).
5. **Giá trị đầu ra chừng mực:** Chạy thử trên 45 văn bản PET có chú giải trước khi áp dụng cho tập chính độc lập → làm **căn cứ về chất lượng để lựa chọn mô hình triển khai nội bộ**.

---

## 3. Bảng Quy ước Thuật ngữ Xuyên suốt

| # | Tránh dùng / Cách gọi cũ | Dùng thống nhất xuyên suốt | Ghi chú áp dụng |
| :-: | :--- | :--- | :--- |
| **1** | Khóa điểm | **Cố định điểm** | Dùng thống nhất trong sơ đồ, quy trình 8 bước và trang lồng. |
| **2** | Biểu diễn trung gian (IR) | **Cấu trúc JSON trung gian (IR)** | Lần đầu viết đầy đủ; các lần sau có thể gọi gọn là **JSON IR**. |
| **3** | Blind LLM Judge | **Mô hình chấm điểm ẩn danh (LLM Judge)** | Lần đầu mở ngoặc `(LLM Judge)`; các lần sau gọi gọn là **mô hình chấm điểm** hoặc **LLM Judge**. |
| **4** | Tính thực dụng (đứng riêng) | **Tính dễ đọc – dễ hiểu (Pragmatic)** | Luôn gắn nghĩa *dễ đọc – dễ hiểu* cho chiều Q4 để tránh hiểu nhầm sang nghĩa "thực dụng" đời thường. |
| **5** | Behavioral Fidelity / Soundness *(để lẫn)* | **Độ đúng hành vi theo văn bản (Fidelity)** vs. **Tính đúng đắn hình thức (Soundness)** | Phân tách rạch ròi ở chiều Q5; không tuyên bố mô hình đạt chuẩn *sound* nếu chưa chạy bộ kiểm chứng hình thức đầy đủ. |
| **6** | Uncertain *(đứng riêng)* | **Chưa đủ căn cứ kết luận (`Uncertain`)** | Báo cáo tỷ lệ tách biệt, không gộp vào nhóm đạt hay nhóm lỗi. |
| **7** | Mô hình vừa phải / quy mô vừa phải | **Mô hình ngôn ngữ nhỏ (SLM)** / **mô hình nhỏ** | Dùng thống nhất xuyên suốt tiêu đề, phụ đề và thân bài cho Qwen3.5-9B. |

---

## 4. Ràng buộc Diễn đạt (Checklist rà soát)

* [ ] Không khẳng định quan hệ nhân quả hay suy rộng kết quả cho mọi mô hình ngôn ngữ nhỏ.
* [ ] Không coi đầu ra của `Qwen3.5-27B` là đáp án chuẩn tuyệt đối.
* [ ] Không đẩy trọng tâm bài sang *Risk-aware Routing* (chỉ nhắc ở bối cảnh tham khảo / hướng mở rộng sau này).
* [ ] Tách bạch kết quả giai đoạn chạy thử (45 văn bản PET) với tập chính độc lập.
