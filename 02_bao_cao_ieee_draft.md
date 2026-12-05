# Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN
## *Building an Evaluation Framework for Small Language Models in Text-to-BPMN Generation*
### *Giao thức Đánh giá Độ đúng Ngữ nghĩa và Hành vi trên Cặp Mô hình Qwen3.5-9B / Qwen3.5-27B*

---

**Tóm tắt—** Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức phải cân nhắc giữa chất lượng đầu ra và chi phí hạ tầng như bộ nhớ GPU và tốc độ xử lý. Câu hỏi thực tiễn đặt ra là: *mô hình ngôn ngữ nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?* Nghiên cứu này xây dựng một khung đánh giá hoàn chỉnh cho bài toán chuyển đổi văn bản mô tả quy trình nghiệp vụ sang sơ đồ chuẩn BPMN 2.0 (Text-to-BPMN) — nơi một sơ đồ có thể hợp lệ hoàn toàn về kỹ thuật nhưng vẫn sai hành vi nghiệp vụ (ví dụ xếp nối tiếp hai bước vốn phải làm song song). Khung đánh giá dùng **Qwen3.5-9B** làm mô hình chính và **Qwen3.5-27B** làm đối chứng cùng họ; cả hai chạy không tinh chỉnh với cùng prompt và cấu hình, sinh **cấu trúc JSON trung gian (IR)** có dẫn chứng từ văn bản nguồn, trong khi việc dịch JSON IR sang BPMN 2.0 XML được tách thành mô-đun mã kiểm chứng độc lập bằng *unit test*. Dựa trên SEQUAL/SIQ, BEF4LLM, benchmark của Kourani et al. và lý thuyết *Workflow Soundness*, khung chấm trực tiếp JSON IR trên 5 chiều (Q1–Q5) với hai kết quả chính là **độ đúng ngữ nghĩa (Q3)** và **độ đúng hành vi theo văn bản (Q5)**, kết hợp bảng 8 lỗi nghiêm trọng (CE1–CE8) và nhãn **chưa đủ căn cứ kết luận (`Uncertain`)**. Để chống thiên lệch, hai bản JSON IR được ẩn danh, chấm độc lập bằng mã, đối chiếu chú giải và **mô hình chấm điểm ẩn danh (LLM Judge)** (`Gemini 3.8 Flash`, *medium reasoning*), rồi **cố định điểm** bằng mã băm SHA-256 trước khi dùng 27B để khoanh vùng khác biệt cần xác minh. Kết quả thực nghiệm trên trọn bộ **45 văn bản PET v1.1** (`90` bản JSON IR) cho thấy 9B xử lý ngang hoặc nhỉnh hơn 27B ở quy trình ít nhánh (`F3 ≤ 1` cổng: 75% vs 69% `Good IR`; `F1 ≤ 80` từ: 77% vs 62%) với chi phí thấp hơn 10.6 lần và độ trễ trung vị nhanh hơn 10.3 lần, nhưng suy giảm mạnh khi số cổng tăng (`F3 ≥ 4`: 0% `Good IR`) và yếu nhất ở cấu trúc song song `AND` (`1.89` vs `3.80`). Toàn bộ mã nguồn, cấu hình và điểm đã cố định được công khai để tái lập hoàn toàn.

**Từ khóa—** Quản trị Quy trình Nghiệp vụ (BPM), Text-to-BPMN, Mô hình Ngôn ngữ Nhỏ (SLM), Cấu trúc JSON Trung gian (IR), Khung Đánh giá Chống Thiên lệch, Phân loại Lỗi.

---

## I. Giới thiệu

Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, mọi tổ chức đều đối mặt với bài toán cân bằng giữa **chất lượng** và **chi phí**. Các mô hình lớn đòi hỏi nhiều bộ nhớ GPU, thời gian phản hồi chậm hơn và chi phí vận hành cao hơn đáng kể, trong khi các **mô hình ngôn ngữ nhỏ (SLM)** có thể chạy gọn nhẹ trên hạ tầng sẵn có và giúp giữ kín dữ liệu nội bộ. Tuy vậy, muốn chọn mô hình một cách có căn cứ, cần trả lời một câu hỏi rất cụ thể: **mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?**

Nghiên cứu này khảo sát câu hỏi đó qua bài toán **Text-to-BPMN** — chuyển đổi văn bản mô tả quy trình nghiệp vụ thành mô hình quy trình chuẩn BPMN 2.0 (gồm các hoạt động, vai trò, rẽ nhánh, song song và vòng lặp). Đây là bài toán đòi hỏi suy luận chặt chẽ: một sơ đồ đúng định dạng kỹ thuật vẫn có thể **sai bản chất nghiệp vụ**. Chẳng hạn, văn bản quy định *"kiểm tra giấy tờ và kiểm tra lệ phí **song song** trước khi phê duyệt"*. Nếu mô hình xếp hai bước này chạy **nối tiếp**, sơ đồ vẫn nhận diện đủ tên bước và hợp lệ hoàn toàn về cú pháp đồ thị, nhưng đã **sai hành vi thực thi**.

Nhiều nghiên cứu gần đây cho thấy mô hình lớn và mô hình nhỏ sau khi tinh chỉnh (*fine-tuning*) có thể sinh BPMN tốt nhờ dùng định dạng trung gian [2]–[4]. Tuy nhiên, trong thực tế triển khai nội bộ, phần lớn tổ chức bắt đầu bằng mô hình sẵn có với prompt tổng quát mà **không tinh chỉnh** do thiếu dữ liệu gán nhãn và nhân lực huấn luyện. Đáng chú ý, ngay cả khi đánh giá mô hình bằng LLM khác (*LLM-as-a-Judge*), các thiên lệch về quy mô hoặc thứ tự so sánh có thể làm méo kết quả nếu không thiết kế quy trình chống thiên lệch [10].

Vì vậy, mục tiêu của báo cáo này là **xây dựng và kiểm chứng một khung đánh giá minh bạch, tái lập được cho mô hình ngôn ngữ nhỏ trong Text-to-BPMN**, phục vụ trả lời câu hỏi trọng tâm (**RQ1**): *Những đặc trưng cấu trúc và mức độ phức tạp nào của quy trình gắn với năng lực và giới hạn của mô hình nhỏ không tinh chỉnh?* Ba đóng góp chính của báo cáo gồm:

1. **D1 — Thiết kế pipeline JSON IR tách biệt khỏi BPMN XML và đối chứng cùng họ:** Dùng cặp `Qwen3.5-9B` (mô hình chính) và `Qwen3.5-27B` (đối chứng cùng họ) chạy cùng cấu hình không tinh chỉnh để sinh **cấu trúc JSON trung gian (IR)** có dẫn chứng nguồn, đồng thời tách việc dịch `JSON IR → BPMN 2.0 XML` thành mô-đun mã kiểm thử độc lập bằng *unit test*.
2. **D2 — Khung đánh giá 5 chiều chống thiên lệch và bảng 8 lỗi nghiêm trọng:** Chấm trực tiếp JSON IR theo 5 chiều (trọng tâm **độ đúng ngữ nghĩa Q3** và **độ đúng hành vi theo văn bản Q5**), áp dụng quy trình 3 bước **ẩn danh → cố định điểm (SHA-256) → mở tên khoanh vùng khác biệt**, kèm danh mục `CE1–CE8` và nhãn **chưa đủ căn cứ kết luận (`Uncertain`)**.
3. **D3 — Kiểm chứng thực nghiệm đầy đủ trên 45 văn bản PET v1.1 và bộ mã tái lập mở:** Cung cấp hồ sơ năng lực, 3 vùng ngưỡng vận hành rõ ràng (`9B` vs `27B`), phân bố lỗi thực tế và bộ mã thuần Python 3.9 giúp bất kỳ người đánh giá nào cũng kiểm tra lại toàn vẹn số liệu bằng một lệnh duy nhất.

---

## II. Nghiên cứu Liên quan và Cơ sở Khoa học

### A. Sinh BPMN từ Văn bản bằng Mô hình Ngôn ngữ
Kourani và cộng sự [2] là một trong những nhóm đầu tiên xây dựng benchmark đánh giá 16 LLM trên 20 quy trình nghiệp vụ, nhấn mạnh yêu cầu xem xét cả luồng điều khiển lẫn hành vi thực thi. Hörner, Möller và Reichert [3] giới thiệu khung *BPMNGen* sinh BPMN 2.0 qua hội thoại và đánh giá cả chất lượng ngữ nghĩa lẫn khả năng dễ hiểu; nghiên cứu chỉ ra rằng LLM xử lý tốt quy trình đơn giản và trung bình nhưng gặp khó khi cấu trúc phức tạp tăng lên. Ở nhóm mô hình nhỏ, Soliman và cộng sự [4] (*Size matters less*) chứng minh rằng mô hình nhỏ được *fine-tune* kết hợp định dạng trung gian (DOT → BPMN XML bằng Python) đạt tốc độ nhanh gấp 6–11 lần và độ chính xác cấu trúc cao. Khoảng trống mà nghiên cứu này giải quyết là: **khi không fine-tune**, mô hình nhỏ phản ứng ra sao trước từng loại cấu trúc và mức độ phức tạp, và cần khung đo nào để đánh giá công bằng?

### B. Nền tảng Khoa học cho Khung Đánh giá
Khung đánh giá của báo cáo kế thừa có chọn lọc 5 nền tảng đã được thẩm định:
* **SEQUAL / SIQ (Krogstie [7]):** Phân tách rõ ba tầng chất lượng — cú pháp (*syntactic*), ngữ nghĩa (*semantic*) và **tính dễ đọc – dễ hiểu (*pragmatic*)** — làm cơ sở giải thích vì sao một mô hình đúng cú pháp vẫn có thể sai nội dung nghiệp vụ.
* **BEF4LLM (Lauer et al. [5]):** Đề xuất khung 4 chiều chất lượng (Validity, Syntactic, Pragmatic, Semantic) với 39 chỉ số cho Text-to-BPMN, đồng thời ghi nhận rằng *mô hình lớn hơn không mặc nhiên luôn sinh mô hình BPMN tốt hơn*. Nghiên cứu kế thừa cấu trúc chiều đo của BEF4LLM để chọn lọc các chỉ số trực tiếp trên JSON IR, không tuyên bố cài đặt toàn bộ 39 chỉ số gốc.
* **Workflow Soundness (van der Aalst et al. [6]):** Định nghĩa chuẩn toán học về tính đúng đắn hình thức của luồng thực thi (khả năng hoàn thành, không *deadlock*, không bước chết). Đây là cơ sở để báo cáo tách rạch ròi giữa **độ đúng hành vi theo văn bản (*Fidelity*)** và **tính đúng đắn hình thức (*Soundness*)**.
* **Kiểm soát thiên lệch LLM-as-a-Judge (Zheng et al. [10]):** Chỉ ra các dạng thiên lệch hệ thống (thiên lệch vị trí, thiên lệch độ dài, thiên lệch nhận diện mô hình) khi dùng LLM chấm điểm, đặt tiền đề trực tiếp cho cơ chế **ẩn danh, chấm tách rời từng bản và cố định điểm trước khi so sánh**.
* **Bài toán cân bằng chất lượng – chi phí (FrugalGPT [8], RouteLLM [9]):** Đặt bối cảnh ứng dụng thực tiễn cho việc đo ranh giới năng lực giữa mô hình nhỏ và mô hình lớn, trước khi tổ chức quyết định cách phân bổ mô hình nội bộ.

### C. Ba Câu hỏi Phân tích (RQ1.1 – RQ1.3)
Từ các nền tảng trên, câu hỏi trung tâm RQ1 được cụ thể hóa thành:
* **RQ1.1 (Hồ sơ năng lực):** `Qwen3.5-9B` xử lý các cấu trúc *tuần tự, rẽ nhánh XOR, song song AND, vòng lặp và đa vai trò* với chất lượng ngữ nghĩa (`Q3`) và hành vi (`Q5`) đến đâu so với `Qwen3.5-27B`?
* **RQ1.2 (Ngưỡng độ phức tạp):** Chất lượng của `9B` và `27B` thay đổi thế nào theo 6 đặc trưng đầu vào (`F1–F6`), và đâu là vùng ngưỡng vận hành thực tế?
* **RQ1.3 (Phân bố lỗi):** Những lỗi nghiêm trọng nào (`CE1–CE8`) xuất hiện phổ biến nhất ở mô hình nhỏ, và mức giảm lỗi ra sao khi nâng lên mô hình 27B?

---

## III. Kiến trúc Khung Đánh giá và Cấu trúc JSON Trung gian (IR)

### A. Lựa chọn Cặp Mô hình Cùng họ và Cấu hình Cố định
Để loại bỏ nhiễu do khác biệt kiến trúc hoặc dữ liệu huấn luyện trước, nghiên cứu chọn cặp mô hình cùng họ **Qwen3.5**: `qwen/qwen3.5-9b` (mô hình nhỏ chính) và `qwen/qwen3.5-27b` (mô hình đối chứng cùng họ). Vai trò của `27B` được giới hạn chặt chẽ: **không coi 27B là đáp án chuẩn tuyệt đối**, mà dùng như mốc đối chứng độc lập và công cụ khoanh vùng khác biệt *sau khi đã cố định điểm*.

Cả hai mô hình nhận cùng một prompt tổng quát dạng *zero-shot* (có bổ sung quy tắc liên thông đồ thị rõ ràng), không tinh chỉnh và không có vòng lặp tự sửa. Trong quá trình chạy dò đường (smoke test), nhóm phát hiện hai nguồn nhiễu hạ tầng quan trọng trên OpenRouter: (1) `27B` mặc định bật chế độ suy luận nội bộ (*reasoning*) không giới hạn còn `9B` mặc định tắt; và (2) chế độ ép `response_format: json_object` gây lỗi lặp chuỗi số ở một số nút phục vụ `27B`. Cả hai yếu tố nhiễu đã được chuẩn hóa trước thực nghiệm chính thức bằng cấu hình cố định giống hệt nhau cho 9B và 27B: `temperature = 0.2`, `top_p = 0.9`, `repetition_penalty = 1.05`, `seed = 42`, `max_tokens = 8192`, `reasoning.enabled = false`, và không dùng cờ ép grammar bên ngoài.

### B. Cấu trúc JSON Trung gian (IR) và Tách biệt Dịch BPMN XML
Thay vì yêu cầu mô hình nhỏ xuất trực tiếp tệp BPMN 2.0 XML dài và rườm rà, cả hai mô hình sinh **cấu trúc JSON trung gian (IR)** gồm 6 trường cốt lõi: `roles`, `activities`, `gateways` (`XOR`/`AND`, vai trò `split`/`join`, điều kiện), `loops` (điểm vào, thân vòng lặp, điều kiện thoát), `sequence_flows` và `end_events`. Mỗi phần tử đều bắt buộc kèm trường **`evidence`** trích dẫn nguyên văn từ văn bản nguồn để kiểm chứng nguồn gốc.

Khung đánh giá **chấm trực tiếp trên JSON IR**. Việc dịch xác định từ JSON IR sang BPMN 2.0 XML (`src/ir_to_bpmn.py`) được tách thành mô-đun mã độc lập và kiểm chứng riêng qua bộ *unit test* (`tests/test_pipeline.py`, kiểm tra đầy đủ luồng tuần tự, cổng song song `AND`, cổng `XOR`, biểu thức điều kiện, cạnh ngược vòng lặp và `laneSet` đa vai trò). Cách tách này bảo đảm điểm đánh giá phản ánh đúng năng lực hiểu quy trình của mô hình ngôn ngữ thay vì chấm lại code chuyển đổi XML.

### C. Khung Đánh giá 5 Chiều, 8 Lỗi Nghiêm trọng và Cơ chế Chống Thiên lệch
Khung kết hợp 3 nguồn bằng chứng có độ tin cậy rõ ràng: (1) kiểm tra tự động bằng mã trực tiếp trên JSON IR (`Q1`, `Q2`, chỉ số cấu trúc `Q4`), (2) đối chiếu văn bản nguồn và chú giải chuẩn của PET, và (3) **mô hình chấm điểm ẩn danh (LLM Judge)** là `google/gemini-3.8-flash` (`reasoning.effort = medium`, `temperature = 0.0`, `seed = 42`, `max_tokens = 24000`) chấm theo thang rubric cố định 1–5.

**Bảng I. Năm chiều đánh giá chất lượng trực tiếp trên JSON IR**

| Chiều | Cơ sở | Nội dung kiểm tra | Vai trò |
| :--- | :--- | :--- | :--- |
| **Q1 – Hợp lệ kỹ thuật** | BEF4LLM | Cú pháp JSON, đủ trường bắt buộc, toàn vẹn tham chiếu ID. | Điều kiện tiên quyết |
| **Q2 – Cú pháp đồ thị** | SIQ, BEF4LLM | Dò đường tĩnh `START → END`: không nút cô lập, mọi nút đến được từ `START` và đi tới được `END`. | Điều kiện tiên quyết |
| **Q3 – Ngữ nghĩa** | SEQUAL, BEF4LLM | 5 tiêu chí `S1–S5` (đủ bước, không bịa, đúng điều kiện, đúng vai trò, đúng trình tự), thang 1–5. | **Kết quả chính** |
| **Q4 – Dễ đọc – dễ hiểu** | SIQ, BEF4LLM | Độ rõ nhãn (1–5) + chỉ số cấu trúc (mật độ, độ dài nhãn, tỷ lệ `evidence`). | Phân tích bổ sung |
| **Q5 – Hành vi** | Kourani, Soundness | **Độ đúng hành vi theo văn bản (*Fidelity*)**: tuần tự, `XOR`, `AND`, vòng lặp, kết thúc (1–5). | **Kết quả chính** |

Bên cạnh điểm số, khung định nghĩa 8 lỗi nghiêm trọng (**Bảng II**) yêu cầu bắt buộc có vị trí phần tử IR và trích dẫn văn bản. Khi văn bản nguồn mơ hồ hoặc thiếu bằng chứng để phân xử, bộ chấm gắn nhãn **chưa đủ căn cứ kết luận (`Uncertain`)** và báo cáo tỷ lệ riêng. Nhãn tổng hợp **`Good IR`** đạt khi vượt qua `Q1`, `Q2`, đạt `Q3 ≥ 4` (có kiểm tra độ nhạy ở mốc 3, 4, 5) và không mắc lỗi `CE1–CE8`.

**Bảng II. Danh mục 8 lỗi nghiêm trọng (CE1–CE8)**

| Mã | Loại lỗi nghiêm trọng | Chiều liên quan |
| :-: | :--- | :--- |
| **CE1** | Thiếu hoạt động bắt buộc | Ngữ nghĩa |
| **CE2** | Sai thứ tự hoạt động | Ngữ nghĩa / Hành vi |
| **CE3** | Sai cấu trúc rẽ nhánh `XOR` | Ngữ nghĩa / Hành vi |
| **CE4** | Sai cấu trúc song song `AND` | Ngữ nghĩa / Hành vi |
| **CE5** | Thiếu điều kiện quan trọng | Ngữ nghĩa |
| **CE6** | Sai điều kiện lặp hoặc thoát lặp | Hành vi |
| **CE7** | Sai hành vi kết thúc quy trình | Hành vi |
| **CE8** | Sai vai trò làm thay đổi nghiệp vụ | Ngữ nghĩa |

Quy trình chống thiên lệch gồm **3 bước thực thi bắt buộc** (không lặp lượt chấm):
1. **Ẩn danh và chấm 5 chiều độc lập:** Với mỗi văn bản, hai bản JSON IR của `9B` và `27B` được xáo trộn ngẫu nhiên bằng `seed = 42` thành `Mẫu A` và `Mẫu B` (tách biệt bảng ánh xạ). Mô hình chấm điểm chấm riêng từng mẫu — khi chấm A hoàn toàn không thấy B — nhằm tránh thiên lệch quy mô và tạo mốc so sánh công bằng.
2. **Cố định điểm bằng SHA-256:** Toàn bộ kết quả chấm ẩn danh được đóng băng thành tệp bất biến `locked_blind_scores.jsonl` kèm mã kiểm toàn vẹn `SHA-256`. Mã nguồn từ chối chạy tiếp bước sau nếu tệp điểm bị chỉnh sửa dù chỉ một ký tự.
3. **Mở tên và khoanh vùng khác biệt:** Sau khi xác minh `SHA-256`, hệ thống mở tên `9B` vs `27B` để khoanh vùng những quy trình có khác biệt điểm, lỗi hoặc cấu trúc cổng, xuất phiếu đối chiếu thủ công để xác minh lại bằng văn bản nguồn và rubric **mà không sửa điểm đã cố định**.

---

## IV. Thiết kế Dữ liệu, Phương pháp Thống kê và Tái lập

Nghiên cứu áp dụng nguyên tắc tách bạch hai giai đoạn dữ liệu: **Giai đoạn chạy thử (*Pilot Study*)** trên tập **PET v1.1** [1] gồm **45 văn bản** mô tả quy trình nghiệp vụ tiếng Anh kèm chú giải thực thể và quan hệ luồng chuẩn; và **Tập chính độc lập (*Main Study*)** dành cho bước kiểm chứng mở rộng ở giai đoạn tiếp theo.

Sáu đặc trưng độ phức tạp đầu vào (`F1–F6`) được trích trực tiếp từ văn bản và chú giải chuẩn PET (độc lập hoàn toàn với đầu ra của mô hình): độ dài văn bản (`F1`, trung bình `151.4` từ), số hoạt động (`F2`, TB `11.2`), số cổng `XOR`/`AND` (`F3`, TB `2.8`; có `36/45` văn bản chứa `XOR`, `8/45` chứa `AND`), số vai trò riêng biệt (`F4`, TB `4.8`; `44/45` đa vai trò), tín hiệu vòng lặp (`F5`, `13/45` văn bản có chu trình luồng hoặc từ khóa lặp), và số quan hệ luồng (`F6`, TB `15.0`).

Mối liên hệ giữa `F1–F6` với `Q3` và `Q5` được đo bằng hệ số tương quan hạng **Spearman ($\rho$)** kèm **khoảng tin cậy 95% (Bootstrap 500 lần)** và kiểm tra **đa cộng tuyến** giữa các biến `F1–F6`. Toàn bộ bộ mã nguồn cài đặt bằng thuần Python 3.9+ (không đòi hỏi thư viện ngoài), lưu đầy đủ dấu vân tay `SHA-256` của tập dữ liệu, cấu hình và điểm đã cố định, cho phép người đánh giá xác minh lại toàn bộ kết quả ngoại tuyến bằng một lệnh duy nhất (`python3 -m src.verify_reproducibility`).

---

## V. Kết quả Thực nghiệm trên Tập Pilot PET (N = 45)

Thực nghiệm hoàn tất trên toàn bộ **45 văn bản PET v1.1** (`90/90` lượt sinh JSON IR và `90/90` lượt chấm ẩn danh thành công, không phát sinh lỗi parse). Mã băm cố định điểm đã xác minh là `3cfd499aaa7a4b5d...4c087c01`. Tổng chi phí toàn thực nghiệm là **\$1.051**, trong đó chi phí sinh của `9B` (**\$0.0180**, độ trễ trung vị `2.66s`) thấp hơn **10.6 lần** và nhanh hơn **10.3 lần** so với `27B` (**\$0.1911**, độ trễ trung vị `27.42s`).

### A. Hồ sơ Năng lực 5 Chiều và Theo Cấu trúc BPMN (RQ1.1)

**Bảng III. Tổng hợp 5 chiều chất lượng, độ nhạy Good IR và Uncertain (N = 45)**

| Mô hình | Q1 (%) | Q2 (%) | **Q3 (Mean)** | Q4 (Dễ đọc) | **Q5 (Mean)** | Good IR (≥3 / ≥4 / ≥5) | Uncertain |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **Qwen3.5-9B** | 75.6% (34/45) | 57.8% (26/45) | **3.09** | 3.42 | **2.93** | 33.3% / **33.3%** / 17.8% | 11.1% (5/45) |
| **Qwen3.5-27B** | 100.0% (45/45) | 84.4% (38/45) | **3.80** | 4.20 | **3.76** | 48.9% / **48.9%** / 31.1% | 42.2% (19/45) |

Phân rã 5 thành phần ngữ nghĩa (`S1–S5`) và 5 cấu trúc BPMN cho thấy một bức tranh phân hóa rất rõ:
* **Điểm mạnh của 9B:** Nhận diện hoạt động (`S1 = 4.18` vs `4.38`), hạn chế bịa hoạt động (`S2 = 4.04` vs `4.51`), gán vai trò (`S4 = 4.00` vs `4.47`), xử lý *đa vai trò* (`3.89` vs `4.35`) và *tuần tự* (`3.64` vs `4.22`).
* **Điểm yếu của 9B:** Suy luận điều kiện rẽ nhánh (`S3 = 3.42` vs `4.27`), sắp xếp luồng trình tự (`S5 = 3.18` vs `3.84`), rẽ nhánh *XOR* (`2.79` vs `3.76`), *vòng lặp* (`2.57` vs `4.08`), và **yếu nhất là cấu trúc song song `AND` (`1.89` vs `3.80`, chênh lệch `-1.91` điểm)**.
* **Độ nhạy ngưỡng `Good IR`:** Tỷ lệ đạt giữ ổn định ở mốc `≥3` và `≥4` (`33.3%` cho 9B; `48.9%` cho 27B) vì hầu hết mẫu điểm 3 đã mang ít nhất một lỗi nghiêm trọng `CE1–CE8`.

### B. Ngưỡng Độ phức tạp của 9B và 27B (RQ1.2)

**Bảng IV. Tương quan Spearman ($\rho$ và 95% CI) giữa F1–F6 với Q3 và Q5 (N = 45)**

| Đặc trưng | 9B · Q3 ($\rho$, 95% CI) | 9B · Q5 ($\rho$, 95% CI) | 27B · Q3 ($\rho$, 95% CI) | 27B · Q5 ($\rho$, 95% CI) |
| :--- | :---: | :---: | :---: | :---: |
| **F1** (Số từ) | `-0.599` `[-0.74, -0.36]` | **`-0.625`** `[-0.77, -0.41]` | `-0.430` `[-0.64, -0.18]` | `-0.335` `[-0.58, -0.05]` |
| **F2** (Số hoạt động) | `-0.542` `[-0.72, -0.30]` | `-0.570` `[-0.75, -0.34]` | `-0.354` `[-0.60, -0.06]` | `-0.317` `[-0.57, -0.06]` |
| **F3** (Số cổng XOR/AND) | **`-0.690`** `[-0.80, -0.50]` | **`-0.688`** `[-0.83, -0.48]` | `-0.405` `[-0.63, -0.14]` | `-0.288` `[-0.54, -0.03]` |
| **F4** (Số vai trò) | `-0.152` `[-0.42, 0.17]` | `-0.296` `[-0.53, -0.00]` | `-0.030` `[-0.32, 0.27]` | `-0.086` `[-0.36, 0.22]` |
| **F5** (Tín hiệu lặp) | `-0.337` `[-0.54, -0.10]` | `-0.226` `[-0.46, 0.00]` | `-0.171` `[-0.43, 0.12]` | `+0.004` `[-0.31, 0.30]` |
| **F6** (Số luồng) | **`-0.675`** `[-0.80, -0.47]` | **`-0.687`** `[-0.81, -0.50]` | `-0.434` `[-0.67, -0.20]` | `-0.323` `[-0.56, -0.07]` |

Số cổng điều khiển (**F3**) và số quan hệ luồng (**F6**) là hai yếu tố liên hệ mạnh nhất với sự suy giảm chất lượng của `9B`, trong khi số vai trò (**F4**) hầu như không gây sụt giảm. Lưu ý kiểm tra đa cộng tuyến cho thấy `F1–F2` ($\rho = 0.93$), `F1–F6` ($\rho = 0.89$) và `F3–F6` ($\rho = 0.87$) tương quan rất mạnh với nhau, nên cần hiểu đây là cụm độ phức tạp cấu trúc tổng hợp chứ không tách rời nhân quả từng biến đơn lẻ.

**Bảng V. Phân tầng ngưỡng vận hành thực tế giữa 9B và 27B (N = 45)**

| Trục phân tầng | Nhóm độ phức tạp | N | 9B (Q3 / Q5 / Good IR) | 27B (Q3 / Q5 / Good IR) |
| :--- | :--- | :-: | :---: | :---: |
| **F3 · Số cổng** | Ít cổng (`F3 ≤ 1`) | 16 | 4.12 / 4.38 / **75%** (12/16) | 4.19 / 4.06 / **69%** (11/16) |
| | Trung bình (`2–3 cổng`) | 15 | 2.93 / 2.47 / **20%** (3/15) | 3.73 / 3.67 / **40%** (6/15) |
| | Nhiều cổng (`F3 ≥ 4`) | 14 | 2.07 / 1.79 / **0%** (0/14) | 3.43 / 3.50 / **36%** (5/14) |
| **F1 · Độ dài** | Ngắn (`≤ 80 từ`) | 13 | 4.08 / 4.23 / **77%** (10/13) | 4.08 / 3.85 / **62%** (8/13) |
| | Trung bình (`81–160 từ`) | 22 | 2.86 / 2.73 / **23%** (5/22) | 3.91 / 4.09 / **59%** (13/22) |
| | Dài (`> 160 từ`) | 10 | 2.30 / 1.70 / **0%** (0/10) | 3.20 / 2.90 / **10%** (1/10) |

Bảng V định hình rõ **3 vùng vận hành thực tiễn** cho triển khai nội bộ:
1. **Vùng 1 (`F3 ≤ 1` cổng hoặc `F1 ≤ 80` từ):** `9B` đạt **75%–77% `Good IR`** (`Q3 > 4.0`, `Q5 > 4.2`), tương đương thậm chí nhỉnh hơn `27B` (`62%–69%`) với chi phí thấp hơn 10.6 lần.
2. **Vùng 2 (`2–3` cổng hoặc `81–160` từ):** `9B` tụt mạnh xuống `20%–23%`, trong khi `27B` đạt `40%–59%` — đây là vùng nâng cấp lên mô hình lớn đem lại lợi ích rõ rệt nhất.
3. **Vùng 3 (`F3 ≥ 4` cổng hoặc `F1 > 160` từ):** `9B` đạt **0% `Good IR`**, và ngay cả `27B` cũng chỉ còn `10%–36%` — bắt buộc phải có con người kiểm tra hoặc chia nhỏ văn bản.

### C. Phân bố Lỗi Nghiêm trọng và Phân tích Ca thực tế (RQ1.3)

**Bảng VI. Phân bố 8 nhóm lỗi nghiêm trọng CE1–CE8 (N = 45)**

| Mã lỗi | Mô tả ngắn | 9B · Lượt (Số VB) | 27B · Lượt (Số VB) | Mức giảm |
| :-: | :--- | :---: | :---: | :-: |
| **CE1** | Thiếu hoạt động bắt buộc | 10 (10/45) | 5 (5/45) | -50% |
| **CE2** | Sai thứ tự hoạt động | 8 (8/45) | 6 (6/45) | -25% |
| **CE3** | Sai cấu trúc rẽ nhánh `XOR` | **19 (17/45)** | **12 (11/45)** | -37% |
| **CE4** | Sai cấu trúc song song `AND` | **13 (13/45)** | 5 (5/45) | -62% |
| **CE5** | Thiếu điều kiện quan trọng | 0 (0/45) | 1 (1/45) | — |
| **CE6** | Sai vòng lặp / thoát lặp | **9 (9/45)** | 1 (1/45) | **-89%** |
| **CE7** | Sai hành vi kết thúc | **8 (7/45)** | 1 (1/45) | **-88%** |
| **CE8** | Sai vai trò đổi nghiệp vụ | 3 (3/45) | 1 (1/45) | -67% |
| **Tổng** | **Tổng lượt lỗi toàn tập** | **70 lượt** | **32 lượt** | **-54%** |

Đối chiếu 2×2 sau khi mở tên cho thấy: `13/45` văn bản cả hai cùng đạt `Good IR`, `9/45` chỉ `27B` đạt, **`2/45` chỉ `9B` đạt** (`doc-10.7`, `doc-10.8`), và `21/45` cả hai chưa đạt. Bốn ca thực tế tiêu biểu minh họa rõ kết quả:
* **`doc-10.1` (29 từ, 4 hoạt động, 1 cổng):** Quy trình ngắn, cả `9B` và `27B` đều đạt `Q1=Đ, Q2=Đ, Q3=5, Q5=5, CE=[]`.
* **`doc-1.1` (159 từ, 11 hoạt động, 5 cổng):** `9B` nhầm cổng `XOR` thành `AND` (`CE3`) và thiếu `AND-join` đồng bộ trước bước lắp ráp (`CE4`) nên chỉ đạt `Q3=2, Q5=2`, còn `27B` đạt trọn `Q1=Đ, Q2=Đ, Q3=4, Q5=5`.
* **`doc-10.8` (77 từ, 8 hoạt động, 1 cổng):** `9B` đạt hoàn hảo `Q3=5, Q5=5`, trong khi `27B` bỏ cô lập hoạt động `A3` trên nhánh rẽ (`Q2=L, CE3, Q5=2`) — khẳng định trực tiếp rằng không được coi mô hình lớn hơn là đáp án chuẩn tuyệt đối [5].
* **`doc-1.4` (220 từ, 11 hoạt động, 1 cổng):** `27B` vượt qua toàn bộ kiểm tra kỹ thuật `Q1, Q2` nhưng vẫn xếp sai thứ tự nghiệp vụ (`CE2`, `Q3=2, Q5=2`) — minh chứng điển hình cho hiện tượng *đúng kỹ thuật nhưng sai hành vi*.

---

## VI. Giả định, Giới hạn và Hướng Phát triển

### A. Giả định Thiết kế
Nghiên cứu đặt ra ba giả định tường minh: (**A1**) đánh giá năng lực gốc của `Qwen3.5-9B` ở cấu hình không tinh chỉnh, một lượt sinh, không tự sửa; (**A2**) dùng `Qwen3.5-27B` làm mốc đối chứng cùng họ để kiểm soát biến nhiễu kiến trúc nhưng không xem là đáp án chuẩn tuyệt đối; và (**A3**) chấm trực tiếp JSON IR và kiểm thử độc lập bộ dịch BPMN XML để tách sai sót mô hình khỏi cú pháp XML.

### B. Các Giới hạn đã Nhận diện
1. **Phạm vi dữ liệu hiện tại:** Toàn bộ số liệu định lượng trong báo cáo thuộc giai đoạn *Pilot Study* trên 45 văn bản PET (tiếng Anh, thiên về một số miền quy trình quen thuộc), chưa đủ để suy rộng cho mọi mô hình nhỏ hoặc tài liệu tiếng Việt nội bộ.
2. **Thẩm định con người và độ ổn định phép đo:** Điểm `Q3–Q5` và lỗi `CE1–CE8` hiện do mô hình chấm điểm ẩn danh (`Gemini 3.8 Flash`, *medium reasoning*) thực hiện. Dù đã áp dụng chấm ẩn danh, cố định điểm SHA-256 và xuất sẵn phiếu kiểm tra chéo thủ công (12 quy trình phân tầng), cần bổ sung đánh giá độc lập từ chuyên gia BPMN và chạy lặp đo độ ổn định nội bộ của Judge để hiệu chuẩn sai lệch hệ thống.
3. **Phân biệt hành vi và tính đúng đắn hình thức:** Phép kiểm tra `Q2` mới dừng ở dò đường đồ thị tĩnh (`START → END`), chưa chạy bộ kiểm chứng trạng thái Petri-net để chứng minh đầy đủ *Workflow Soundness* [6].
4. **Đa cộng tuyến giữa đặc trưng đầu vào:** `F1`, `F2`, `F3`, `F6` tương quan mạnh (`0.61–0.93`), do đó mọi tương quan Spearman chỉ mang tính quan sát thực nghiệm, không khẳng định quan hệ nhân quả đơn biến.

### C. Hướng Phát triển (Future Work)
1. **Triển khai Tập chính độc lập (*Main Study*):** Thu thập và phân tầng tập văn bản độc lập với PET (từ benchmark công khai như Kourani et al. [2] và tài liệu quy trình tiếng Việt nội bộ) để kiểm chứng lại 3 vùng ngưỡng vừa phát hiện.
2. **Thẩm định chuyên gia & hiệu chuẩn Judge:** Hoàn tất kiểm tra chéo thủ công bởi chuyên gia BPMN (đo hệ số đồng thuận Cohen's $\kappa$ / Krippendorff's $\alpha$) và chạy chế độ `--stability-check` đo độ ổn định nội bộ của mô hình chấm điểm.
3. **Kiểm chứng hình thức & mở rộng họ mô hình:** Tích hợp bộ kiểm tra *Workflow Soundness* trên BPMN XML xuất từ JSON IR, đồng thời mở rộng so sánh sang các họ mô hình nhỏ khác (như Llama, Gemma, Phi).
4. **Ứng dụng lựa chọn mô hình nội bộ:** Tận dụng 3 vùng ngưỡng `F3 / F1 / F2` đã đo đạc để thiết kế quy tắc lọc đầu vào đơn giản, minh bạch (dùng `9B` cho quy trình ít nhánh, chuyển lên `27B` hoặc rà soát thủ công khi mật độ cổng cao).

---

## VII. Kết luận

Báo cáo đã xây dựng và kiểm chứng thực nghiệm một **khung đánh giá hoàn chỉnh cho mô hình ngôn ngữ nhỏ trong bài toán Text-to-BPMN**, xuất phát từ bài toán cân bằng chất lượng và chi phí khi tự triển khai mô hình xử lý tài liệu nội bộ. Bằng việc kết hợp cấu trúc JSON trung gian có dẫn chứng nguồn, tách biệt bộ dịch BPMN XML bằng *unit test*, đánh giá 5 chiều trọng tâm ngữ nghĩa – hành vi và áp dụng cơ chế chống thiên lệch **ẩn danh → cố định điểm SHA-256 → khoanh vùng khác biệt**, khung đã cho thấy năng lực phân tách rõ ràng trên trọn bộ 45 văn bản PET v1.1. Kết quả cung cấp căn cứ định lượng cụ thể: `Qwen3.5-9B` đáp ứng tốt và tiết kiệm gấp ~10 lần ở các quy trình ngắn, ít rẽ nhánh (`F3 ≤ 1` cổng hoặc `F1 ≤ 80` từ), nhưng suy giảm mạnh khi nhiều cổng điều khiển hoặc xuất hiện cấu trúc song song `AND` — đây là cơ sở rõ ràng để tổ chức lựa chọn mô hình và bố trí kiểm tra phù hợp khi triển khai thực tế.

---

## Tài liệu Tham khảo

[1] P. Bellan, H. van der Aa, M. Dragoni, C. Ghidini, and S. P. Ponzetto, “PET: An Annotated Dataset for Process Extraction from Natural Language Text,” *arXiv preprint arXiv:2203.04860*, 2022. https://arxiv.org/abs/2203.04860  
[2] H. Kourani, A. Berti, D. Schuster, and W. M. P. van der Aalst, “Evaluating large language models on business process modeling: framework, benchmark, and self-improvement analysis,” *Software and Systems Modeling*, 2025. https://doi.org/10.1007/s10270-025-01318-w  
[3] L. F. Hörner, M. Möller, and M. Reichert, “Automatically Generating BPMN 2.0 Process Models from Natural Language Process Descriptions: Challenges, Framework, Quality Assessment,” *Business & Information Systems Engineering*, vol. 68, no. 1, pp. 59–83, 2026. https://doi.org/10.1007/s12599-025-00983-x  
[4] G. Soliman, N. A. Wars, and H. Hesham, “Size matters less: how fine-tuned small LLMs excel in BPMN generation,” *Journal of Electrical Systems and Information Technology*, 2025. https://doi.org/10.1186/s43067-025-00288-9  
[5] C. Lauer, P. Pfeiffer, A. Rombach, and N. Mehdiyev, “Assessing the Business Process Modeling Competences of Large Language Models,” *Information Systems*, vol. 142, 102761, 2026 (arXiv:2601.21787). https://arxiv.org/abs/2601.21787  
[6] W. M. P. van der Aalst et al., “Soundness of Workflow Nets: Classification, Decidability, and Analysis,” *Formal Aspects of Computing*, vol. 23, pp. 333–363, 2011. https://doi.org/10.1007/s00165-010-0161-4  
[7] J. Krogstie, *Quality in Business Process Modeling*. Springer, 2016.  
[8] L. Chen, M. Zaharia, and J. Zou, “FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance,” *Transactions on Machine Learning Research (TMLR)*, 2024.  
[9] I. Ong et al., “RouteLLM: Learning to Route LLMs from Preference Data,” *ICLR*, 2025.  
[10] L. Zheng et al., “Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena,” *Advances in Neural Information Processing Systems (NeurIPS)*, 2023.
