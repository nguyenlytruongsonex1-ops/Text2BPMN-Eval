# Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN
## *Building an Evaluation Framework for Small Language Models in Text-to-BPMN Generation*
### *Giao thức Đánh giá Độ đúng Ngữ nghĩa và Hành vi trên Cặp Mô hình Qwen3.5-9B / Qwen3.5-27B*

---

**Tóm tắt—** Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức phải cân nhắc giữa chất lượng đầu ra và chi phí hạ tầng như bộ nhớ GPU và tài nguyên tính toán. Câu hỏi thực tiễn đặt ra là mô hình ngôn ngữ nhỏ đáp ứng tác vụ đến đâu và những trường hợp nào cần được kiểm tra kỹ hơn. Nghiên cứu này khảo sát bài toán chuyển đổi văn bản mô tả quy trình nghiệp vụ sang mô hình BPMN 2.0 (Text-to-BPMN), nơi một sơ đồ có thể hợp lệ về mặt kỹ thuật nhưng vẫn sai lệch về ngữ nghĩa hoặc hành vi thực thi. Để trả lời có hệ thống câu hỏi nghiên cứu trọng tâm (RQ1) trong điều kiện không tinh chỉnh (*fine-tuning*), báo cáo trình bày thiết kế khung đánh giá và giao thức thực nghiệm sử dụng **Qwen3.5-9B** làm đối tượng chính và **Qwen3.5-27B** làm mô hình đối chứng cùng họ. Cả hai mô hình nhận cùng văn bản và cấu hình cố định để sinh **cấu trúc JSON trung gian (IR)** có dẫn chứng nguồn. Kế thừa các nền tảng SEQUAL/SIQ, BEF4LLM, benchmark của Kourani et al. và lý thuyết *Workflow Soundness*, khung đánh giá xét năm chiều chất lượng (Q1–Q5) — lấy **độ đúng ngữ nghĩa (Q3)** và **độ đúng hành vi theo văn bản (Q5)** làm hai kết quả chính — kết hợp bảng phân loại 8 lỗi nghiêm trọng (CE1–CE8). Nhằm hạn chế thiên lệch, hai JSON IR được chấm riêng, ẩn danh thông qua kiểm tra bằng mã, đối chiếu văn bản/chú giải và **mô hình chấm điểm ẩn danh (LLM Judge)** theo rubric; sau khi **cố định điểm**, JSON IR của 27B chỉ được dùng để khoanh vùng các khác biệt cần xác minh lại bằng văn bản nguồn và rubric. Khung được triển khai qua hai giai đoạn tách bạch gồm chạy thử trên 45 văn bản PET có chú giải và thực nghiệm chính thức trên tập dữ liệu độc lập, nhằm cung cấp căn cứ về chất lượng cho việc lựa chọn mô hình triển khai nội bộ.

**Từ khóa—** Business Process Management, Text-to-BPMN, Small Language Models, Intermediate Representation, Evaluation Framework, Error Taxonomy.

---

## I. Giới thiệu

Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức luôn phải cân nhắc sự đánh đổi giữa chất lượng và chi phí. Các mô hình lớn thường đòi hỏi nhiều bộ nhớ GPU, năng lực tính toán và chi phí vận hành cao hơn đáng kể, trong khi các mô hình ngôn ngữ nhỏ (SLM) cho phép triển khai gọn nhẹ và chủ động kiểm soát dữ liệu nội bộ. Tuy nhiên, để đưa ra quyết định triển khai có cơ sở, cần trả lời một câu hỏi trực diện: **mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?**

Nghiên cứu này khảo sát câu hỏi trên thông qua bài toán **chuyển đổi văn bản mô tả quy trình nghiệp vụ sang mô hình BPMN 2.0 (Text-to-BPMN)** — một tác vụ cốt lõi trong Quản trị Quy trình Nghiệp vụ (BPM) và Hệ thống Thông tin. Để tạo ra một mô hình BPMN có giá trị sử dụng, hệ thống không chỉ cần nhận diện đúng các hoạt động (*activities*) và vai trò (*roles*), mà còn phải suy luận chính xác điều kiện rẽ nhánh, cấu trúc song song, vòng lặp và quan hệ luồng điều khiển. Một thách thức đặc trưng của bài toán là tính hợp lệ kỹ thuật không bảo đảm tính đúng đắn nghiệp vụ. Chẳng hạn, khi văn bản yêu cầu *kiểm tra giấy tờ và kiểm tra lệ phí song song trước khi phê duyệt*, sơ đồ do mô hình sinh ra có thể nhận diện đúng cả hai bước và hợp lệ hoàn toàn về cú pháp đồ thị lẫn BPMN XML, nhưng vẫn **sai hành vi** nếu xếp hai bước này thực hiện nối tiếp.

Các nghiên cứu gần đây cho thấy mô hình ngôn ngữ kết hợp biểu diễn trung gian có thể cải thiện đáng kể khả năng sinh BPMN [2, 3]. Đối với mô hình nhỏ, các kết quả tích cực hiện nay chủ yếu gắn với quá trình tinh chỉnh (*fine-tuning*) trên dữ liệu chuyên biệt [4], vốn không mặc nhiên suy rộng sang bối cảnh tổ chức sử dụng mô hình sẵn có với prompt tổng quát mà không huấn luyện bổ sung. Vì vậy, trước khi kết luận về năng lực của mô hình nhỏ, cần một khung đánh giá minh bạch, kiểm soát được thiên lệch và tách bạch rõ sai sót kỹ thuật với sai sót ngữ nghĩa – hành vi.

Báo cáo này tập trung **xây dựng khung đánh giá và giao thức thực nghiệm** nhằm trả lời câu hỏi nghiên cứu chính (**RQ1**): *Những đặc trưng cấu trúc và mức độ phức tạp nào của quy trình nghiệp vụ có liên hệ với năng lực và giới hạn của mô hình ngôn ngữ nhỏ trong Text-to-BPMN khi không tinh chỉnh?* Ba đóng góp trực tiếp của báo cáo gồm:

* **D1 — Quy trình sinh cấu trúc JSON trung gian (IR) có dẫn chứng và đối chứng cùng họ:** Thiết kế pipeline song song trên cặp **Qwen3.5-9B** (đối tượng chính) và **Qwen3.5-27B** (đối chứng cùng họ) trong cấu hình cố định, không tinh chỉnh, nhằm tách suy luận nghiệp vụ khỏi cú pháp XML và kiểm soát biến nhiễu về họ mô hình.
* **D2 — Khung đánh giá 5 chiều chống thiên lệch và hệ thống 8 lỗi nghiêm trọng:** Kết hợp ba nguồn bằng chứng (kiểm tra bằng mã, đối chiếu văn bản/chú giải, mô hình chấm điểm ẩn danh theo rubric), áp dụng cơ chế chấm riêng – ẩn danh – **cố định điểm** trước khi dùng IR của 27B để khoanh vùng khác biệt cần xác minh, cùng danh mục lỗi `CE1–CE8` và nhãn **chưa đủ căn cứ kết luận (`Uncertain`)**.
* **D3 — Giao thức thực nghiệm hai giai đoạn tách bạch:** Chuẩn hóa lộ trình chạy thử trên tập PET (45 văn bản có chú giải) để kiểm định độ ổn định của phép đo trước khi áp dụng trên tập dữ liệu chính độc lập, kèm phương pháp phân tích 6 đặc trưng phức tạp (`F1–F6`) làm căn cứ về chất lượng cho việc lựa chọn mô hình triển khai nội bộ.

---

## II. Nghiên cứu Liên quan và Cơ sở Lý thuyết

### A. Chuyển đổi Văn bản thành BPMN bằng Mô hình Ngôn ngữ
Kourani và cộng sự [2] đánh giá 16 mô hình ngôn ngữ lớn trên 20 quy trình nghiệp vụ, đề xuất khung benchmark xem xét đồng thời luồng điều khiển và sự phù hợp hành vi. Hörner và cộng sự [3] khảo sát hướng sinh BPMN 2.0 dựa trên hội thoại và ghi nhận rằng các quy trình có cấu trúc phức tạp vẫn là thách thức đáng kể đối với mô hình ngôn ngữ. Ở nhóm mô hình nhỏ, nghiên cứu *Size matters less* [4] chứng minh rằng SLM được tinh chỉnh chuyên biệt kết hợp biểu diễn trung gian có thể đạt kết quả tốt trong sinh BPMN. Tuy nhiên, khoảng trống còn bỏ ngỏ là cách đánh giá hệ thống năng lực thực chất và điểm yếu của mô hình nhỏ khi triển khai trực tiếp bằng prompt tổng quát mà không tinh chỉnh.

### B. Cơ sở Đánh giá Chất lượng Mô hình Quy trình
Khung đánh giá trong báo cáo kế thừa có chọn lọc từ bốn nền tảng:

* **SEQUAL / SIQ [7]:** Cung cấp cơ sở lý thuyết tách bạch chất lượng cú pháp (*syntactic*), chất lượng ngữ nghĩa (*semantic*) và **tính dễ đọc – dễ hiểu (*pragmatic*)**, giải thích vì sao một mô hình đúng cú pháp vẫn có thể sai ngữ nghĩa hoặc khó diễn giải.
* **BEF4LLM [5]:** Đề xuất khung đánh giá năng lực sinh BPMN của LLM theo 4 chiều với 39 chỉ số, bao gồm kiểm tra BPMN XML. Báo cáo kế thừa cấu trúc chiều đo để chọn lọc các phép đo phù hợp cho RQ1, không tuyên bố triển khai toàn bộ 39 chỉ số gốc.
* **Workflow Soundness [6]:** Cung cấp chuẩn hình thức về khả năng hoàn thành, kết thúc đúng và không tồn tại hoạt động chết (*dead activities*), làm cơ sở phân định rạch ròi giữa **độ đúng hành vi theo văn bản (*Fidelity*)** và **tính đúng đắn hình thức (*Soundness*)**.
* **Bài toán lựa chọn và phân bổ mô hình [8, 9]:** Các công trình như FrugalGPT và RouteLLM đặt bối cảnh tham khảo về việc cân bằng chất lượng – chi phí khi lựa chọn giữa mô hình nhỏ và mô hình lớn; trong nghiên cứu này, trọng tâm là cung cấp **bằng chứng định lượng về chất lượng** trước khi bàn tới các cơ chế chọn mô hình tự động ở giai đoạn sau.

### C. Khoảng trống và Hệ thống Câu hỏi Phân tích
Để làm rõ năng lực thực chất và ranh giới rủi ro của mô hình nhỏ không tinh chỉnh, RQ1 được cụ thể hóa thành ba câu hỏi phân tích:

* **RQ1.1 (Năng lực theo cấu trúc):** Mô hình nhỏ (`Qwen3.5-9B`) biểu diễn các cấu trúc tuần tự, rẽ nhánh `XOR`, song song `AND`, vòng lặp và đa vai trò với chất lượng ngữ nghĩa và hành vi như thế nào?
* **RQ1.2 (Độ phức tạp – Chất lượng):** Chất lượng đầu ra thay đổi ra sao theo độ dài văn bản, số hoạt động, số cổng điều khiển, số vai trò, sự hiện diện vòng lặp và số quan hệ luồng?
* **RQ1.3 (Đặc trưng lỗi):** Những loại lỗi nghiêm trọng nào thường xuất hiện ở mô hình nhỏ và chúng liên hệ như thế nào với các đặc trưng đầu vào?

---

## III. Kiến trúc Thực nghiệm và Cấu trúc JSON Trung gian (IR)

### A. Phạm vi và Cấu hình Cố định
Nghiên cứu sử dụng cặp mô hình cùng họ **Qwen3.5** nhằm kiểm soát biến nhiễu về kiến trúc và dữ liệu huấn luyện trước:
* **Qwen3.5-9B** là đối tượng nghiên cứu chính, đại diện cho mô hình ngôn ngữ nhỏ phù hợp triển khai nội bộ.
* **Qwen3.5-27B** là mô hình đối chứng cùng họ ở quy mô lớn hơn. Đầu ra của 27B **không được xem là đáp án chuẩn tuyệt đối**, mà đóng vai trò đối chứng hỗ trợ rà soát khác biệt sau khi điểm đã được cố định.

Cả hai mô hình chạy ở cấu hình hoàn toàn tương đương: sử dụng cùng văn bản đầu vào, cùng prompt BPMN tổng quát, cùng lược đồ JSON IR, **không tinh chỉnh** và không áp dụng vòng lặp tự sửa lỗi. Để bảo đảm tính tái lập, toàn bộ tham số (mã phiên bản mô hình, phiên bản prompt, lược đồ JSON IR, `temperature`, `top-p`, giới hạn token, `seed` và số lần sinh) được cố định và lưu trong *Model Registry* trước khi thực nghiệm chính thức.

### B. Kiến trúc Pipeline và Thiết kế JSON IR
Hình 1 mô tả luồng xử lý và đánh giá độc lập giữa hai mô hình. Mọi kết quả sinh ra — kể cả lỗi cú pháp JSON hoặc thiếu trường — đều được lưu nguyên trạng để phản ánh trung thực năng lực mô hình.

```text
                Process Text (Văn bản quy trình đầu vào)
                       ┌──────────────────────┐
                       ▼                      ▼
                 Qwen3.5-9B             Qwen3.5-27B
             (Đối tượng chính)      (Đối chứng cùng họ)
                       │                      │
                       ▼                      ▼
             JSON IR 9B (Lưu trữ)   JSON IR 27B (Lưu trữ)
                       └──────────┬───────────┘
                                  ▼
              [1] Ẩn danh mô hình (Mẫu A / Mẫu B)
                       ┌──────────┴───────────┐
                       ▼                      ▼
            Chấm 5 chiều độc lập (A)  Chấm 5 chiều độc lập (B)
          [Kiểm tra bằng mã + Văn bản/Chú giải + LLM Judge theo rubric]
                       └──────────┬───────────┘
                                  ▼
              [2] Cố định điểm độc lập (không sửa lại)
                                  │
                                  ▼
       [3] Mở tên & dùng JSON IR 27B khoanh vùng khác biệt
           ──► Xác minh bằng văn bản nguồn & rubric
                                  │
                                  ▼
                  Tổng hợp kết quả cho RQ1.1 – RQ1.3
```
*Hình 1: Kiến trúc thực nghiệm hai nhánh độc lập và quy trình chấm ẩn danh – cố định điểm.*

**Cấu trúc JSON trung gian (IR)** được thiết kế nhằm tách riêng năng lực hiểu logic quy trình của mô hình khỏi cú pháp BPMN XML rườm rà (phần ánh xạ sang BPMN XML do mã nguồn đảm nhận). Lược đồ JSON IR gồm sáu nhóm thành phần cốt lõi: `roles`, `activities`, `gateways` (`XOR`/`AND` kèm điều kiện), `loops` (nút vào, thân vòng lặp và điều kiện thoát), `sequence_flows` và `end_events`. Mỗi thành phần bắt buộc có trường **`evidence`** trích dẫn đoạn văn bản nguồn tương ứng để phục vụ đối chiếu trực tiếp. Phạm vi biểu đạt của IR được giới hạn rõ ràng ở các cấu trúc cốt lõi nhằm tránh quy nhầm giới hạn của lược đồ thành lỗi suy luận của mô hình 9B.

---

## IV. Khung Đánh giá và Phân loại Lỗi

### A. Ba Nguồn Bằng chứng và 5 Chiều Chất lượng
Khung đánh giá phân biệt ba nguồn bằng chứng theo mức độ xác định: (1) **bằng chứng kiểm tra bằng mã trực tiếp trên JSON IR** (tính hợp lệ lược đồ, toàn vẹn tham chiếu và thuộc tính đồ thị), (2) **bằng chứng đối chiếu trực tiếp** (văn bản nguồn và chú giải tham chiếu khi có), và (3) **nhận định của mô hình chấm điểm ẩn danh (LLM Judge)** theo rubric cố định cho các tiêu chí ngữ nghĩa và hành vi phức tạp. Việc dịch xác định từ JSON IR sang BPMN 2.0 XML được tách thành một mô-đun mã độc lập và kiểm chứng bằng *unit test*, giúp khung đánh giá tập trung hoàn toàn vào chất lượng JSON IR do mô hình sinh ra. Bảng 1 tóm tắt 5 chiều đánh giá `Q1–Q5`.

**Bảng 1: Tổng hợp 5 chiều đánh giá chất lượng trên JSON IR**

| Chiều | Cơ sở kế thừa | Phạm vi đo lường | Vai trò trong khung |
| :--- | :--- | :--- | :--- |
| **Q1 – Tính hợp lệ kỹ thuật** *(Validity)* | BEF4LLM | Hợp lệ cú pháp JSON IR, đủ trường bắt buộc, toàn vẹn tham chiếu ID. | Điều kiện kỹ thuật tiên quyết |
| **Q2 – Cú pháp** *(Syntactic)* | SIQ, BEF4LLM | Nút bắt đầu/kết thúc, liên kết luồng, nút cô lập, tính liên thông đồ thị. | Điều kiện kỹ thuật tiên quyết |
| **Q3 – Ngữ nghĩa** *(Semantic)* | SEQUAL, BEF4LLM | 5 thành phần `S1–S5`: đủ hoạt động, không thêm sai, đúng điều kiện, đúng vai trò, đúng trình tự. | **Biến kết quả chính** |
| **Q4 – Tính dễ đọc – dễ hiểu** *(Pragmatic)* | SIQ, BEF4LLM | Độ rõ nhãn, quy mô mô hình, mật độ liên kết, độ phức tạp cổng điều khiển. | Phân tích bổ sung *(đại diện cấu trúc)* |
| **Q5 – Hành vi** *(Behavioral)* | Kourani, Soundness | Thứ tự thực thi, rẽ nhánh `XOR`, song song `AND`, vòng lặp, hành vi kết thúc. | **Biến kết quả chính** |

Trong đó, **Q3 (Độ đúng ngữ nghĩa)** và **Q5 (Độ đúng hành vi theo văn bản)** là hai biến kết quả chính cho RQ1; `Q1` và `Q2` đóng vai trò điều kiện kỹ thuật tiên quyết; `Q4` được sử dụng như nhóm chỉ số cấu trúc bổ sung (do chưa có người dùng cuối đánh giá trực tiếp). Cụ thể:
* `Q3` được phân rã thành năm tiêu chí: `S1` (đủ hoạt động bắt buộc), `S2` (không thêm hoặc diễn giải sai hoạt động), `S3` (đúng điều kiện rẽ nhánh), `S4` (đúng vai trò thực hiện) và `S5` (quan hệ trình tự phù hợp văn bản). Khi tập dữ liệu có chú giải tham chiếu tương thích (như PET), khung tính bổ sung `Precision`, `Recall` và `F1` ở cấp hoạt động hoặc quan hệ.
* Đối với `Q5`, khung phân biệt rõ **độ đúng hành vi theo văn bản (*Behavioral Fidelity*)** — hành vi quy trình khớp với mô tả nghiệp vụ — với **tính đúng đắn hình thức (*Workflow Soundness*)** như không *deadlock* hay không có hoạt động chết. Khi chưa chạy bộ kiểm chứng trạng thái hình thức đầy đủ, báo cáo chỉ ghi nhận kết quả của các phép kiểm tra hành vi đã thực hiện mà không tuyên bố mô hình đạt chuẩn *sound*.

### B. Hệ thống Phân loại 8 Lỗi Nghiêm trọng (CE1–CE8)
Phục vụ RQ1.3, khung đề xuất 8 mã lỗi nghiêm trọng (Bảng 2). Mọi lỗi khi gán nhãn đều phải chỉ rõ vị trí trong JSON IR và trích dẫn bằng chứng từ văn bản nguồn. Các trường hợp thiếu bằng chứng hoặc hai mô hình khác nhau trong khi văn bản nguồn không đủ rõ ràng để phân xử được gắn nhãn **chưa đủ căn cứ kết luận (`Uncertain`)** và báo cáo tỷ lệ riêng, không gộp vào nhóm đạt hay nhóm lỗi.

**Bảng 2: Danh mục phân loại 8 lỗi nghiêm trọng**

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

### C. Quy trình Chấm Ẩn danh, Cố định Điểm và Kiểm chứng Phép đo
Để giảm thiểu thiên lệch xác nhận, **mô hình chấm điểm ẩn danh (LLM Judge)** sử dụng rubric cố định và được tách khỏi mô hình sinh IR khi khả thi. Quy trình gồm 8 bước nghiêm ngặt:
1. Kiểm tra tự động tính hợp lệ lược đồ, toàn vẹn tham chiếu và cú pháp đồ thị trực tiếp trên **JSON IR** bằng mã (`Q1`, `Q2`).
2. Ẩn danh hoàn toàn nguồn gốc mô hình sinh (`9B` hay `27B`).
3. Chấm điểm độc lập từng JSON IR theo văn bản nguồn và chú giải (nếu có).
4. Đánh giá chi tiết các tiêu chí ngữ nghĩa (`Q3`), tính dễ đọc – dễ hiểu (`Q4`) và hành vi (`Q5`).
5. Lưu điểm số, mã lỗi `CE1–CE8` (hoặc `Uncertain`) kèm trích dẫn bằng chứng cụ thể.
6. **Cố định điểm độc lập** trước khi đối chiếu hai mô hình.
7. So sánh JSON IR của 9B và 27B nhằm **khoanh vùng các khác biệt** để rà soát, giải thích nguyên nhân lỗi bằng văn bản nguồn và rubric; hệ thống **không được phép sửa điểm đã cố định** chỉ vì 9B khác 27B.
8. Tổng hợp kết quả theo từng chiều riêng rẽ thay vì gộp thành một điểm số đơn nhất.

Ngoài điểm từng chiều, nhãn tổng hợp thứ cấp **`Good IR`** được xác định khi đầu ra vượt qua `Q1` và `Q2`, đạt ngưỡng ngữ nghĩa từ `4/5` trở lên theo rubric 5 mức (từ sai lệch nghiêm trọng ở mức 1 đến đầy đủ không lỗi ở mức 5) và không mắc lỗi `CE1–CE8` đã xác nhận. Nghiên cứu thực hiện phân tích độ nhạy theo ngưỡng để tránh phụ thuộc cứng vào mốc `4/5`.

Về độ tin cậy của phép đo, giai đoạn chạy thử kiểm tra **độ ổn định nội bộ** của mô hình chấm điểm ẩn danh bằng cách chấm lặp trên cùng tập mẫu IR để đo mức độ nhất quán điểm và mã lỗi. Đồng thời, nhóm nghiên cứu thực hiện **kiểm tra chéo thủ công** trên một tập con phân tầng (10–15 quy trình) theo cùng rubric nhằm tạo mức đối chứng tối thiểu khi chưa có hội đồng chuyên gia độc lập.

---

## V. Thiết kế Dữ liệu, Thống kê và Kế hoạch Triển khai

### A. Tách bạch Giai đoạn Chạy thử (PET) và Tập Chính Độc lập
Nhằm tránh tinh chỉnh giao thức ngay trên tập dữ liệu dùng để rút ra kết luận, nghiên cứu chia dữ liệu thành hai giai đoạn tách bạch hoàn toàn:
* **Giai đoạn chạy thử (*Pilot Study*) — Tập PET [1]:** Gồm 45 văn bản mô tả quy trình kèm chú giải thực thể và quan hệ. Giai đoạn này dùng để kiểm thử pipeline sinh JSON IR, bộ chuyển đổi sang BPMN XML, rubric chấm điểm, độ ổn định của LLM Judge và nhận diện sớm các mẫu lỗi. Mọi kết quả trên PET chỉ mang tính thăm dò.
* **Thực nghiệm chính thức (*Main Study*) — Tập chính độc lập:** Sử dụng bộ quy trình độc lập với PET, tuyển chọn từ các nguồn benchmark công khai (như tập của Kourani et al. [2]) kết hợp bổ sung các mẫu kiểm soát độ phức tạp, phân tầng đều theo cấu trúc (*tuần tự, `XOR`, `AND`, vòng lặp và đa vai trò*).

### B. Đặc trưng Độ phức tạp Đầu vào và Phân tích Thống kê
Để trả lời RQ1.2, 6 đặc trưng đầu vào (Bảng 3) được trích xuất độc lập từ văn bản hoặc chú giải nhằm khảo sát mối liên hệ với `Q3` và `Q5`.

**Bảng 3: Sáu đặc trưng độ phức tạp đầu vào khảo sát trong RQ1.2**

| Mã | Đặc trưng | Mã | Đặc trưng |
| :-: | :--- | :-: | :--- |
| **F1** | Độ dài văn bản | **F4** | Số vai trò |
| **F2** | Số hoạt động | **F5** | Sự hiện diện vòng lặp |
| **F3** | Số cổng `XOR`/`AND` | **F6** | Số quan hệ luồng |

Phân tích thống kê áp dụng hệ số tương quan **Spearman** (hoặc kiểm định phi tham số phù hợp cỡ mẫu), báo cáo kèm cỡ mẫu, kích thước hiệu ứng và khoảng tin cậy khi khả thi. Các đặc trưng `F1–F6` được kiểm tra tương quan chéo/đa cộng tuyến trước khi diễn giải. Nếu sinh lặp nhiều lần trên cùng văn bản, các lần sinh được xử lý như phép đo lặp thay vì mẫu độc lập.

### C. Lộ trình Thực hiện và Tiêu chí Hoàn thành
Kế hoạch triển khai gồm 8 pha tuần tự (Bảng 4).

**Bảng 4: Lộ trình triển khai theo từng giai đoạn (P1–P8)**

| Pha | Công việc trọng tâm | Đầu ra chính |
| :-: | :--- | :--- |
| **P1** | Chốt tổng quan, cấu hình cặp Qwen3.5-9B/27B, prompt và lược đồ JSON IR | Research Protocol |
| **P2** | Xây dựng bộ kiểm tra tự động bằng mã (Q1, Q2) & ánh xạ BPMN XML | Evaluation Code |
| **P3** | Chạy thử trên 45 văn bản PET có chú giải | Pilot Findings |
| **P4** | Đo độ ổn định LLM Judge, kiểm tra chéo thủ công, chốt giao thức | Final Eval Protocol |
| **P5** | Chuẩn bị và phân tầng tập dữ liệu Main Study độc lập | Main Study Dataset |
| **P6** | Chạy thực nghiệm chính thức trên 9B và 27B | Experimental Results |
| **P7** | Phân tích định lượng, độ phức tạp và phân loại lỗi (RQ1.1–RQ1.3) | RQ1 Analysis |
| **P8** | Tổng hợp kết quả và hoàn thiện báo cáo nghiên cứu | Research Report |

Nghiên cứu đạt tiêu chí hoàn thành khi bàn giao đủ bốn đầu ra: **O1** (hồ sơ năng lực theo cấu trúc của 9B), **O2** (mối liên hệ độ phức tạp – chất lượng), **O3** (bản đồ lỗi thường gặp `CE1–CE8`) và **O4** (căn cứ thực nghiệm về chất lượng cho việc lựa chọn mô hình triển khai nội bộ), đồng thời bảo đảm pipeline tái lập được và tách bạch kết quả chạy thử với tập chính.

---

## VI. Giới hạn và Hướng Phát triển

> **Lưu ý diễn giải:** Mọi kết luận rút ra từ khung đánh giá mang tính quan sát thực nghiệm trên cặp mô hình và tập dữ liệu cụ thể; nghiên cứu không khẳng định quan hệ nhân quả và không mặc nhiên suy rộng cho mọi mô hình ngôn ngữ nhỏ.

Bốn giới hạn chính đã được nhận diện để kiểm soát trong quá trình thực nghiệm: (1) giả định `27B` tốt hơn `9B` không đúng tuyệt đối trên mọi quy trình — đó là lý do `27B` chỉ dùng để khoanh vùng khác biệt sau khi cố định điểm; (2) mô hình chấm điểm ẩn danh có thể còn sai lệch hệ thống khi chưa có đánh giá độc lập từ chuyên gia BPMN; (3) kiểm tra cấu trúc đồ thị bằng mã chưa chứng minh đầy đủ **tính đúng đắn hình thức (*Soundness*)**; và (4) các đặc trưng phức tạp `F1–F6` thường tương quan mạnh với nhau trong dữ liệu thực tế.

Trong các giai đoạn tiếp theo, nghiên cứu hướng tới: bổ sung thẩm định bởi chuyên gia BPMN (*Human Validation*) để hiệu chuẩn độ lệch của mô hình chấm điểm, tích hợp bộ kiểm chứng hình thức cho hành vi thực thi, mở rộng khảo sát sang các họ mô hình ngôn ngữ nhỏ khác, và tận dụng bằng chứng chất lượng thu được làm nền tảng cho các chiến lược lựa chọn hoặc phân bổ mô hình theo mức độ rủi ro ở bước sau.

---

## VII. Kết luận

Báo cáo đã xây dựng khung đánh giá và giao thức thực nghiệm cho mô hình ngôn ngữ nhỏ trong bài toán Text-to-BPMN, xuất phát từ nhu cầu cân bằng chất lượng và chi phí khi tự triển khai mô hình xử lý tài liệu nội bộ. Điểm cốt lõi của khung nằm ở việc kết hợp cấu trúc JSON trung gian (IR) có dẫn chứng nguồn, đối chứng cùng họ không tinh chỉnh (`Qwen3.5-9B` và `Qwen3.5-27B`), hệ thống đánh giá 5 chiều trọng tâm ngữ nghĩa – hành vi, cùng quy trình chấm ẩn danh và **cố định điểm** trước khi dùng 27B khoanh vùng khác biệt cần xác minh. Giao thức này tạo nền tảng minh bạch, có thể tái lập để triển khai chạy thử trên tập PET và thực nghiệm chính thức trên dữ liệu độc lập, cung cấp căn cứ rõ ràng về chất lượng cho quyết định lựa chọn mô hình triển khai nội bộ.

---

## Tài liệu Tham khảo

[1] P. Bellan et al., “PET: An Annotated Dataset for Process Extraction from Natural Language Text,” 2022. https://arxiv.org/abs/2203.04860  
[2] H. Kourani, A. Berti, D. Schuster, and W. M. P. van der Aalst, “Evaluating large language models on business process modeling: framework, benchmark, and self-improvement analysis,” *Software and Systems Modeling*, 2025. https://doi.org/10.1007/s10270-025-01318-w  
[3] Hörner et al., “Automatically Generating BPMN 2.0 Process Models from Natural Language Process Descriptions,” *Business & Information Systems Engineering*, 2026. https://doi.org/10.1007/s12599-025-00983-x  
[4] “Size matters less: how fine-tuned small LLMs excel in BPMN generation,” 2025. https://doi.org/10.1186/s43067-025-00288-9  
[5] Lauer et al., “Assessing the Business Process Modeling Competences of Large Language Models,” 2026. https://arxiv.org/abs/2601.21787  
[6] W. M. P. van der Aalst et al., “Soundness of Workflow Nets: Classification, Decidability, and Analysis,” *Formal Aspects of Computing*, 2011. https://doi.org/10.1007/s00165-010-0161-4  
[7] J. Krogstie, *Quality in Business Process Modeling*. Springer, 2016.  
[8] L. Chen et al., “FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance,” *TMLR*, 2024. https://mlanthology.org/tmlr/2024/chen2024tmlr-frugalgpt/  
[9] I. Ong et al., “RouteLLM: Learning to Route LLMs from Preference Data,” *ICLR*, 2025.
