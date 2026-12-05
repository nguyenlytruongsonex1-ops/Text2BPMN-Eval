#import "ieee_vi.typ": ieee

#show: ieee.with(
  title: [Xây dựng khung đánh giá cho mô hình ngôn ngữ nhỏ trong chuyển đổi văn bản thành BPMN],
  abstract: [
    Khi tự triển khai mô hình ngôn ngữ cho tài liệu nội bộ, tổ chức cần cân bằng giữa chất lượng đầu ra và chi phí hạ tầng. Nghiên cứu này khảo sát câu hỏi: “mô hình ngôn ngữ nhỏ đáp ứng tác vụ chuyển đổi văn bản thành sơ đồ quy trình BPMN 2.0 (Text-to-BPMN) đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?” Chúng tôi xây dựng một khung đánh giá chống thiên lệch trên cặp mô hình cùng họ không tinh chỉnh `Qwen3.5-9B` (chính) và `Qwen3.5-27B` (đối chứng). Hai mô hình sinh cấu trúc JSON trung gian (IR) có dẫn chứng nguồn, trong khi việc dịch sang BPMN 2.0 XML được tách thành mô-đun kiểm chứng độc lập. Khung chấm trực tiếp JSON IR trên năm chiều chất lượng (trọng tâm ngữ nghĩa và hành vi theo văn bản) kèm tám nhóm lỗi nghiêm trọng và nhãn chưa đủ căn cứ kết luận, theo quy trình ba bước: ẩn danh chấm độc lập, cố định điểm bằng mã băm SHA-256 và mở tên để khoanh vùng khác biệt. Thử nghiệm trên toàn bộ 45 văn bản quy trình PET v1.1 (90 bản JSON IR) cho thấy ở quy trình ít rẽ nhánh (tối đa 1 cổng điều khiển hoặc không quá 80 từ), mô hình 9B đạt tỷ lệ hợp chuẩn 75%–77% (ngang hoặc nhỉnh hơn mức 62%–69% của 27B) với chi phí thấp hơn 10,6 lần và độ trễ trung vị nhanh hơn 10,3 lần; ngược lại, chất lượng của 9B giảm về 0% khi có từ 4 cổng trở lên và yếu nhất ở cấu trúc song song `AND` (1,89 so với 3,80/5). Giới hạn hiện tại là số liệu mới thuộc giai đoạn chạy thử trên tập PET tiếng Anh và dựa trên mô hình chấm tự động, cần tiếp tục đối chiếu chuyên gia và kiểm chứng trên tập chính độc lập. Mã nguồn và tài liệu bổ sung công khai tại: #link("https://github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval")[github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval].
  ],
  authors: (
    (
      name: "Nguyễn Lý Trường Sơn – MSHV: 26848192",
      department: [GVHD: TS Nguyễn Thanh Bình],
      email: link("https://github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval")[github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval],
    ),
  ),
  index-terms: (
    "quản trị quy trình nghiệp vụ (BPM)",
    "Text-to-BPMN",
    "mô hình ngôn ngữ nhỏ (SLM)",
    "cấu trúc JSON trung gian (IR)",
    "khung đánh giá chống thiên lệch",
    "phân loại lỗi",
  ),
  paper-size: "a4",
  bibliography: bibliography("refs.bib"),
  figure-supplement: [Hình],
)

= Giới thiệu

Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức phải cân bằng giữa *chất lượng* và *chi phí*. Các mô hình lớn đòi hỏi nhiều bộ nhớ GPU, thời gian phản hồi chậm hơn và chi phí vận hành cao hơn đáng kể, trong khi các *mô hình ngôn ngữ nhỏ (SLM)* có thể chạy gọn nhẹ trên hạ tầng sẵn có và giúp giữ kín dữ liệu nội bộ. Để lựa chọn mô hình một cách có căn cứ, bài toán thực tiễn đặt ra là: _mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?_

Nghiên cứu này khảo sát câu hỏi đó qua bài toán *Text-to-BPMN* — chuyển đổi văn bản mô tả quy trình nghiệp vụ thành mô hình quy trình chuẩn BPMN 2.0 (gồm các hoạt động, vai trò, rẽ nhánh, song song và vòng lặp). Đây là bài toán đòi hỏi suy luận chặt chẽ vì một sơ đồ đúng định dạng kỹ thuật vẫn có thể sai bản chất nghiệp vụ. Chẳng hạn, văn bản quy định _“kiểm tra giấy tờ và kiểm tra lệ phí *song song* trước khi phê duyệt”_; nếu mô hình xếp hai bước này chạy *nối tiếp*, sơ đồ vẫn đủ tên bước và hợp lệ hoàn toàn về cú pháp đồ thị, nhưng đã *sai hành vi thực thi*.

Nhiều nghiên cứu gần đây cho thấy mô hình lớn và mô hình nhỏ sau khi tinh chỉnh (_fine-tuning_) có thể sinh BPMN tốt nhờ dùng định dạng trung gian @kourani2025evaluating @horner2026bpmngen @soliman2025size. Tuy nhiên, khi triển khai nội bộ ban đầu, phần lớn tổ chức dùng mô hình sẵn có với prompt tổng quát mà *không tinh chỉnh* do thiếu dữ liệu gán nhãn và nguồn lực huấn luyện. Ngoài ra, khi dùng mô hình ngôn ngữ khác làm bộ chấm tự động (_LLM-as-a-Judge_), thiên lệch về quy mô hoặc thứ tự so sánh có thể làm sai lệch kết quả nếu thiếu cơ chế kiểm soát @zheng2023judging.

Mục tiêu của nghiên cứu này là *xây dựng và kiểm chứng một khung đánh giá minh bạch, tái lập được cho mô hình ngôn ngữ nhỏ trong Text-to-BPMN*, tập trung trả lời câu hỏi trọng tâm (*RQ1*): _Những đặc trưng cấu trúc và mức độ phức tạp nào của quy trình gắn với năng lực và giới hạn của mô hình nhỏ không tinh chỉnh?_ Ba đóng góp chính gồm:

1. *D1 — Thiết kế pipeline cấu trúc JSON trung gian (IR) tách biệt khỏi BPMN XML và đối chứng cùng họ:* Dùng cặp `Qwen3.5-9B` (mô hình nhỏ chính) và `Qwen3.5-27B` (đối chứng cùng họ) chạy không tinh chỉnh với cùng cấu hình để sinh JSON IR có dẫn chứng nguồn, đồng thời tách việc dịch sang BPMN 2.0 XML thành mô-đun kiểm thử độc lập.
2. *D2 — Khung đánh giá 5 chiều chống thiên lệch và bảng 8 lỗi nghiêm trọng:* Chấm trực tiếp JSON IR theo 5 chiều (trọng tâm độ đúng ngữ nghĩa `Q3` và độ đúng hành vi theo văn bản `Q5`), áp dụng quy trình 3 bước _ẩn danh #sym.arrow.r cố định điểm (SHA-256) #sym.arrow.r mở tên khoanh vùng khác biệt_, kèm danh mục `CE1`–`CE8` và nhãn chưa đủ căn cứ kết luận (`Uncertain`).
3. *D3 — Kiểm chứng thực nghiệm trên 45 văn bản PET v1.1:* Cung cấp hồ sơ năng lực, 3 vùng ngưỡng vận hành giữa `9B` và `27B`, phân bố lỗi thực tế và bộ mã tái lập kèm *Tài liệu bổ sung* công khai trên GitHub.

= Nghiên cứu liên quan và cơ sở khoa học

== Sinh BPMN từ văn bản bằng mô hình ngôn ngữ

Kourani và cộng sự @kourani2025evaluating xây dựng benchmark đánh giá 16 LLM trên 20 quy trình nghiệp vụ, nhấn mạnh yêu cầu xem xét cả luồng điều khiển lẫn hành vi thực thi. Hörner, Möller và Reichert @horner2026bpmngen đề xuất khung _BPMNGen_ sinh BPMN 2.0 qua hội thoại, chỉ ra rằng LLM xử lý tốt quy trình đơn giản và trung bình nhưng gặp khó khi cấu trúc phức tạp tăng lên. Ở nhóm mô hình nhỏ, Soliman và cộng sự @soliman2025size chứng minh rằng mô hình nhỏ được tinh chỉnh kết hợp định dạng trung gian đạt tốc độ nhanh gấp 6–11 lần và độ chính xác cấu trúc cao. Khoảng trống nghiên cứu giải quyết ở đây là: *khi không tinh chỉnh*, mô hình nhỏ phản ứng ra sao trước từng loại cấu trúc và mức độ phức tạp, và cần khung đo nào để đánh giá công bằng?

== Nền tảng khoa học cho khung đánh giá

Khung đánh giá kế thừa có chọn lọc 5 nền tảng đã được thẩm định:
- *SEQUAL / SIQ @krogstie2016sequal:* Phân tách ba tầng chất lượng — cú pháp (_syntactic_), ngữ nghĩa (_semantic_) và *tính dễ đọc – dễ hiểu (_pragmatic_)* — giải thích vì sao một sơ đồ đúng cú pháp vẫn có thể sai nội dung nghiệp vụ.
- *BEF4LLM @lauer2026bef4llm:* Đề xuất khung 4 chiều chất lượng (Validity, Syntactic, Pragmatic, Semantic) với 39 chỉ số cho Text-to-BPMN, đồng thời ghi nhận rằng _mô hình lớn hơn không mặc nhiên luôn sinh mô hình tốt hơn_. Nghiên cứu kế thừa cấu trúc chiều đo để chọn lọc các chỉ số áp dụng trực tiếp trên JSON IR.
- *Workflow Soundness @vanderaalst2011soundness:* Định nghĩa chuẩn toán học về tính đúng đắn hình thức của luồng thực thi (khả năng hoàn thành, không _deadlock_, không bước chết). Đây là cơ sở để tách rạch ròi giữa *độ đúng hành vi theo văn bản (_Fidelity_)* và *tính đúng đắn hình thức (_Soundness_)*.
- *Kiểm soát thiên lệch LLM-as-a-Judge @zheng2023judging:* Chỉ ra thiên lệch vị trí, độ dài và nhận diện mô hình khi dùng LLM chấm điểm, làm tiền đề trực tiếp cho cơ chế ẩn danh, chấm tách rời từng bản và cố định điểm trước khi so sánh.
- *Cân bằng chất lượng – chi phí @chen2024frugalgpt @ong2025routellm:* Đặt bối cảnh ứng dụng thực tiễn cho việc đo ranh giới năng lực giữa mô hình nhỏ và mô hình lớn trước khi tổ chức lựa chọn cấu hình triển khai nội bộ.

== Ba câu hỏi phân tích (RQ1.1 – RQ1.3)

Từ các nền tảng trên, câu hỏi trung tâm RQ1 được cụ thể hóa thành:
- *RQ1.1 (Hồ sơ năng lực):* `Qwen3.5-9B` xử lý các cấu trúc _tuần tự, rẽ nhánh XOR, song song AND, vòng lặp và đa vai trò_ với chất lượng ngữ nghĩa (`Q3`) và hành vi (`Q5`) đến đâu so với `Qwen3.5-27B`?
- *RQ1.2 (Ngưỡng độ phức tạp):* Chất lượng của `9B` và `27B` thay đổi thế nào theo 6 đặc trưng đầu vào (`F1`–`F6`), và đâu là vùng ngưỡng vận hành thực tế?
- *RQ1.3 (Phân bố lỗi):* Những lỗi nghiêm trọng nào (`CE1`–`CE8`) xuất hiện phổ biến nhất ở mô hình nhỏ, và mức giảm lỗi ra sao khi nâng lên mô hình `27B`?

= Kiến trúc khung đánh giá và JSON IR

== Cặp mô hình cùng họ và cấu hình cố định

Để loại bỏ nhiễu do khác biệt kiến trúc hoặc dữ liệu huấn luyện trước, nghiên cứu chọn cặp mô hình cùng họ *Qwen3.5*: `Qwen3.5-9B` (mô hình nhỏ chính) và `Qwen3.5-27B` (đối chứng cùng họ). Vai trò của `27B` được giới hạn chặt chẽ: *không coi `27B` là đáp án chuẩn tuyệt đối*, mà dùng như mốc đối chứng độc lập và công cụ khoanh vùng khác biệt sau khi đã cố định điểm.

Cả hai mô hình nhận cùng một prompt tổng quát dạng _zero-shot_ (kèm quy tắc liên thông đồ thị), không tinh chỉnh, không vòng lặp tự sửa, và dùng chung cấu hình giải mã cố định (`temperature = 0.2`, `top_p = 0.9`, `repetition_penalty = 1.05`, `seed = 42`, `max_tokens = 8192`, tắt chế độ suy luận nội bộ và không dùng ép grammar ngoài để tránh nhiễu phân phối đầu ra).

== Cấu trúc JSON trung gian (IR) và tách biệt dịch XML

Thay vì yêu cầu mô hình nhỏ xuất trực tiếp tệp BPMN 2.0 XML dài và dễ lỗi thẻ đóng/mở, cả hai mô hình sinh *cấu trúc JSON trung gian (IR)* gồm 6 trường cốt lõi: `roles`, `activities`, `gateways` (`XOR`/`AND`, vai trò `split`/`join`, điều kiện), `loops` (điểm vào, thân vòng lặp, điều kiện thoát), `sequence_flows` và `end_events`. Mỗi phần tử đều bắt buộc kèm trường `evidence` trích dẫn nguyên văn từ văn bản nguồn.

Khung đánh giá *chấm trực tiếp trên JSON IR*. Việc dịch xác định từ JSON IR sang BPMN 2.0 XML được tách thành mô-đun mã độc lập và kiểm chứng riêng qua bộ _unit test_ (kiểm tra luồng tuần tự, cổng song song `AND`, cổng `XOR`, biểu thức điều kiện, cạnh ngược vòng lặp và `laneSet` đa vai trò). Cách tách này bảo đảm điểm đánh giá phản ánh đúng năng lực hiểu quy trình của mô hình ngôn ngữ thay vì chấm lại mã chuyển đổi XML.

== Khung 5 chiều, 8 lỗi nghiêm trọng và chống thiên lệch

Khung kết hợp 3 nguồn bằng chứng: (1) kiểm tra tự động bằng mã trực tiếp trên JSON IR (`Q1`, `Q2`, chỉ số cấu trúc `Q4`), (2) đối chiếu văn bản nguồn và chú giải chuẩn của PET, và (3) *mô hình chấm điểm ẩn danh (LLM Judge)* (`Gemini 3.8 Flash`, mức suy luận `medium`, `temperature = 0.0`, `seed = 42`) chấm theo rubric cố định thang 1–5. Năm chiều đo được tổng hợp trong @tab:dimensions.

#figure(
  caption: [Năm chiều đánh giá chất lượng trực tiếp trên JSON IR],
  placement: top,
  table(
    columns: (auto, auto, 1fr, auto),
    align: (left, left, left, left),
    inset: (x: 4pt, y: 3.5pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 5 { (bottom: 0.8pt) } else { none },
    table.header[*Chiều*][*Cơ sở*][*Nội dung kiểm tra*][*Vai trò*],
    [*Q1* Hợp lệ], [BEF4LLM], [Cú pháp JSON, đủ trường, toàn vẹn ID.], [Tiên quyết],
    [*Q2* Cú pháp], [SIQ, BEF4LLM], [Dò đường tĩnh `START`#sym.arrow.r`END`, không nút cô lập.], [Tiên quyết],
    [*Q3* Ngữ nghĩa], [SEQUAL, BEF4LLM], [5 tiêu chí `S1`–`S5` (đủ bước, không bịa, điều kiện, vai trò, trình tự).], [*Chính*],
    [*Q4* Dễ đọc], [SIQ, BEF4LLM], [Độ rõ nhãn (1–5) và tỷ lệ `evidence`.], [Bổ sung],
    [*Q5* Hành vi], [Kourani, Soundness], [Độ đúng hành vi theo văn bản (_Fidelity_): tuần tự, `XOR`, `AND`, lặp, kết thúc.], [*Chính*],
  )
) <tab:dimensions>

#figure(
  caption: [Danh mục 8 lỗi nghiêm trọng (CE1–CE8)],
  placement: top,
  table(
    columns: (auto, 1fr, auto),
    align: (center, left, left),
    inset: (x: 5pt, y: 3pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 8 { (bottom: 0.8pt) } else { none },
    table.header[*Mã*][*Loại lỗi nghiêm trọng*][*Chiều liên quan*],
    [*CE1*], [Thiếu hoạt động bắt buộc], [Ngữ nghĩa],
    [*CE2*], [Sai thứ tự hoạt động], [Ngữ nghĩa / Hành vi],
    [*CE3*], [Sai cấu trúc rẽ nhánh `XOR`], [Ngữ nghĩa / Hành vi],
    [*CE4*], [Sai cấu trúc song song `AND`], [Ngữ nghĩa / Hành vi],
    [*CE5*], [Thiếu điều kiện quan trọng], [Ngữ nghĩa],
    [*CE6*], [Sai điều kiện lặp hoặc thoát lặp], [Hành vi],
    [*CE7*], [Sai hành vi kết thúc quy trình], [Hành vi],
    [*CE8*], [Sai vai trò làm thay đổi nghiệp vụ], [Ngữ nghĩa],
  )
) <tab:errors>

Bên cạnh điểm số, khung định nghĩa 8 lỗi nghiêm trọng (@tab:errors) yêu cầu dẫn chứng vị trí phần tử IR và trích dẫn văn bản. Khi văn bản nguồn mơ hồ hoặc thiếu bằng chứng phân xử, bộ chấm gắn nhãn *chưa đủ căn cứ kết luận (`Uncertain`)* và báo cáo tách biệt. Nhãn tổng hợp *`Good IR`* đạt khi vượt qua `Q1`, `Q2`, đạt `Q3 ≥ 4` (có kiểm tra độ nhạy ở mốc 3, 4, 5) và không mắc lỗi `CE1`–`CE8`.

#figure(
  kind: image,
  placement: top,
  scope: "parent",
  caption: [Kiến trúc khung đánh giá 3 bước chống thiên lệch và tách biệt mô-đun dịch BPMN XML.],
  {
    set text(size: 7.5pt)
    let box-style(title, body, fill-col: rgb("#f7f9fc"), stroke-col: rgb("#2c5282")) = rect(
      width: 100%,
      inset: 5pt,
      radius: 2pt,
      fill: fill-col,
      stroke: 0.6pt + stroke-col,
      align(center)[*#title* \ #text(size: 7pt, fill: rgb("#333333"))[#body]]
    )
    grid(
      columns: (1.1fr, 0.15fr, 1.3fr, 0.15fr, 1.3fr, 0.15fr, 1.2fr),
      align: horizon,
      box-style("1. Đầu vào & Sinh JSON IR", "Văn bản nguồn\nQwen3.5-9B & 27B\n(cùng cấu hình, có evidence)"),
      align(center)[#sym.arrow.r],
      box-style("2a. Ẩn danh & Chấm độc lập", "Trộn ngẫu nhiên Mẫu A / B\nMã kiểm tra Q1–Q2\nLLM Judge Q3–Q5, CE1–CE8"),
      align(center)[#sym.arrow.r],
      box-style("2b. Cố định điểm", "Khóa tệp điểm bất biến\nMã kiểm toàn vẹn SHA-256\n(không cho phép sửa điểm)", fill-col: rgb("#fffaf0"), stroke-col: rgb("#b7791f")),
      align(center)[#sym.arrow.r],
      box-style("3. Mở tên & Khoanh vùng", "Xác minh SHA-256\nĐối chiếu 9B vs 27B\nKiểm tra lại theo rubric", fill-col: rgb("#f0fff4"), stroke-col: rgb("#276749")),
    )
    v(4pt)
    align(center)[
      #rect(width: 62%, inset: 4pt, radius: 2pt, fill: rgb("#f8fafc"), stroke: (dash: "dashed", thickness: 0.6pt, paint: rgb("#4a5568")))[
        #text(size: 7pt)[*Mô-đun tách biệt:* `JSON IR` #sym.arrow.r `BPMN 2.0 XML` (kiểm chứng độc lập bằng _unit test_, không trộn vào điểm đánh giá mô hình)]
      ]
    ]
  }
) <fig:architecture>

Quy trình chống thiên lệch (@fig:architecture) gồm 3 bước thực thi bắt buộc:
1. *Ẩn danh và chấm độc lập:* Hai bản JSON IR của `9B` và `27B` cho mỗi văn bản được tráo ngẫu nhiên thành `Mẫu A` và `Mẫu B` với bảng ánh xạ tách rời; mô hình chấm điểm chấm riêng từng mẫu để loại bỏ thiên lệch quy mô.
2. *Cố định điểm bằng SHA-256:* Toàn bộ kết quả chấm ẩn danh được đóng băng thành tệp bất biến kèm mã kiểm toàn vẹn `SHA-256` nhằm ngăn chỉnh sửa hậu kiểm.
3. *Mở tên và khoanh vùng khác biệt:* Sau khi xác minh `SHA-256`, hệ thống mở tên `9B` và `27B` để khoanh vùng những quy trình có chênh lệch điểm, lỗi hoặc cấu trúc cổng phục vụ đối chiếu theo văn bản nguồn và rubric *mà không sửa điểm đã cố định*.

= Thiết kế dữ liệu và phương pháp thống kê

Nghiên cứu áp dụng nguyên tắc tách bạch hai giai đoạn dữ liệu: *giai đoạn chạy thử (_pilot study_)* trên tập *PET v1.1* @bellan2022pet gồm *45 văn bản* mô tả quy trình nghiệp vụ tiếng Anh kèm chú giải thực thể và quan hệ luồng chuẩn; và *tập chính độc lập (_main study_)* dành cho bước kiểm chứng mở rộng ở giai đoạn tiếp theo.

Sáu đặc trưng độ phức tạp đầu vào (`F1`–`F6`) được trích trực tiếp từ văn bản và chú giải chuẩn PET (độc lập với đầu ra mô hình): độ dài văn bản (`F1`, trung bình `151,4` từ), số hoạt động (`F2`, trung bình `11,2`), số cổng `XOR`/`AND` (`F3`, trung bình `2,8`; gồm `36/45` văn bản có `XOR`, `8/45` có `AND`), số vai trò riêng biệt (`F4`, trung bình `4,8`; `44/45` đa vai trò), tín hiệu vòng lặp (`F5`, `13/45` văn bản có chu trình luồng hoặc từ khóa lặp), và số quan hệ luồng (`F6`, trung bình `15,0`).

Mối liên hệ giữa `F1`–`F6` với `Q3` và `Q5` được đo bằng hệ số tương quan hạng *Spearman ($rho$)* kèm *khoảng tin cậy 95% (Bootstrap 500 lần)* và kiểm tra đa cộng tuyến giữa các biến đầu vào. Toàn bộ mã nguồn thuần Python 3.9+, cấu hình, dữ liệu PET, tệp điểm cố định SHA-256 và *Tài liệu bổ sung* (Bảng I–IX) được lưu trữ tại kho GitHub của dự án.

= Kết quả thực nghiệm trên tập Pilot PET (N = 45)

Thực nghiệm hoàn tất trên toàn bộ 45 văn bản PET v1.1 (`90/90` lượt sinh JSON IR và `90/90` lượt chấm ẩn danh thành công, không lỗi phân tích cú pháp; mã SHA-256 cố định điểm: `3cfd499aaa7a4b5d...4c087c01`). Tổng chi phí chạy thực nghiệm là \$1,051; trong đó chi phí sinh của `9B` (\$0,0180, độ trễ trung vị `2,66s`) thấp hơn *10,6 lần* và nhanh hơn *10,3 lần* so với `27B` (\$0,1911, độ trễ trung vị `27,42s`).

== Hồ sơ năng lực 5 chiều và theo cấu trúc BPMN (RQ1.1)

#figure(
  caption: [Tổng hợp 5 chiều chất lượng, độ nhạy Good IR và Uncertain (N = 45)],
  placement: top,
  {
    set text(size: 7.4pt)
    table(
      columns: (auto, 1fr, 1fr, auto, auto, auto, 1.3fr, 1fr),
      align: (left, center, center, center, center, center, center, center),
      inset: (x: 2.2pt, y: 3pt),
      stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 2 { (bottom: 0.8pt) } else { none },
      table.header[*Mô hình*][*Q1*][*Q2*][*Q3*][*Q4*][*Q5*][*Good IR* \ (≥3/≥4/≥5)][*Uncertain*],
      [*9B*], [75,6% \ (34/45)], [57,8% \ (26/45)], [*3,09*], [3,42], [*2,93*], [33,3% / *33,3%* \ / 17,8%], [11,1% \ (5/45)],
      [*27B*], [100% \ (45/45)], [84,4% \ (38/45)], [*3,80*], [4,20], [*3,76*], [48,9% / *48,9%* \ / 31,1%], [42,2% \ (19/45)],
    )
  }
) <tab:rq11>

Kết quả tổng hợp tại @tab:rq11 và phân rã theo 5 thành phần ngữ nghĩa (`S1`–`S5`, chi tiết tại *Bảng I, Tài liệu bổ sung*) cùng 5 cấu trúc BPMN (@fig:constructs) cho thấy sự phân hóa rõ rệt:
- *Điểm mạnh của `9B`:* Nhận diện hoạt động (`S1 = 4,18` so với `4,38`), hạn chế bịa bước (`S2 = 4,04` so với `4,51`), gán vai trò (`S4 = 4,00` so với `4,47`), xử lý đa vai trò (`3,89` so với `4,35`) và luồng tuần tự (`3,64` so với `4,22`).
- *Điểm yếu của `9B`:* Suy luận điều kiện rẽ nhánh (`S3 = 3,42` so với `4,27`), sắp xếp trình tự (`S5 = 3,18` so với `3,84`), rẽ nhánh `XOR` (`2,79` so với `3,76`), vòng lặp (`2,57` so với `4,08`), và *yếu nhất là cấu trúc song song `AND` (`1,89` so với `3,80`, chênh lệch `-1,91` điểm)*.
- *Độ nhạy ngưỡng `Good IR`:* Tỷ lệ đạt giữ nguyên ở mốc `≥ 3` và `≥ 4` (`33,3%` cho `9B`; `48,9%` cho `27B`) do phần lớn mẫu đạt điểm 3 đã mang ít nhất một lỗi nghiêm trọng `CE1`–`CE8`.

#figure(
  kind: image,
  placement: top,
  caption: [Điểm trung bình theo 5 cấu trúc BPMN giữa `Qwen3.5-9B` và `Qwen3.5-27B` (thang 1–5).],
  {
    set text(size: 7.5pt)
    let bar-row(label, v9, v27, highlight: false) = {
      let w9 = (v9 / 5.0) * 100%
      let w27 = (v27 / 5.0) * 100%
      grid(
        columns: (5.2em, 1fr, 4.4em),
        gutter: 4pt,
        align: horizon,
        if highlight { text(weight: "bold", fill: rgb("#c53030"))[#label] } else { label },
        stack(
          spacing: 2pt,
          box(width: 100%, height: 6pt, fill: rgb("#edf2f7"), rect(width: w9, height: 6pt, fill: if highlight { rgb("#c53030") } else { rgb("#2b6cb0") })),
          box(width: 100%, height: 6pt, fill: rgb("#edf2f7"), rect(width: w27, height: 6pt, fill: rgb("#718096"))),
        ),
        align(right)[
          #text(size: 6.8pt, fill: if highlight { rgb("#c53030") } else { rgb("#2b6cb0") })[*#v9*] / #text(size: 6.8pt, fill: rgb("#4a5568"))[#v27]
        ]
      )
    }
    rect(width: 100%, inset: 6pt, stroke: 0.5pt + rgb("#cbd5e0"), radius: 2pt)[
      #bar-row("Đa vai trò", 3.89, 4.35)
      #v(4pt)
      #bar-row("Tuần tự", 3.64, 4.22)
      #v(4pt)
      #bar-row("XOR", 2.79, 3.76)
      #v(4pt)
      #bar-row("Vòng lặp", 2.57, 4.08)
      #v(4pt)
      #bar-row("AND", 1.89, 3.80, highlight: true)
      #v(4pt)
      #align(center)[#text(size: 6.8pt)[#box(width: 7pt, height: 7pt, fill: rgb("#2b6cb0")) Qwen3.5-9B #h(8pt) #box(width: 7pt, height: 7pt, fill: rgb("#718096")) Qwen3.5-27B #h(8pt) #box(width: 7pt, height: 7pt, fill: rgb("#c53030")) Điểm yếu lớn nhất (AND)]]
    ]
  }
) <fig:constructs>

== Ngưỡng độ phức tạp của 9B và 27B (RQ1.2)

#figure(
  caption: [Tương quan Spearman ($rho$, 95% CI) giữa F1–F6 với Q3 và Q5 (N = 45)],
  placement: top,
  {
    set text(size: 7.2pt)
    table(
      columns: (auto, 1fr, 1fr, 1fr, 1fr),
      align: (left, center, center, center, center),
      inset: (x: 2pt, y: 3pt),
      stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 6 { (bottom: 0.8pt) } else { none },
      table.header[*Biến*][*9B · Q3*][*9B · Q5*][*27B · Q3*][*27B · Q5*],
      [*F1* Từ], [-0,599 \ `[-0,74;-0,36]`], [*-0,625* \ `[-0,77;-0,41]`], [-0,430 \ `[-0,64;-0,18]`], [-0,335 \ `[-0,58;-0,05]`],
      [*F2* Bước], [-0,542 \ `[-0,72;-0,30]`], [-0,570 \ `[-0,75;-0,34]`], [-0,354 \ `[-0,60;-0,06]`], [-0,317 \ `[-0,57;-0,06]`],
      [*F3* Cổng], [*-0,690* \ `[-0,80;-0,50]`], [*-0,688* \ `[-0,83;-0,48]`], [-0,405 \ `[-0,63;-0,14]`], [-0,288 \ `[-0,54;-0,03]`],
      [*F4* Vai trò], [-0,152 \ `[-0,42;0,17]`], [-0,296 \ `[-0,53;-0,00]`], [-0,030 \ `[-0,32;0,27]`], [-0,086 \ `[-0,36;0,22]`],
      [*F5* Lặp], [-0,337 \ `[-0,54;-0,10]`], [-0,226 \ `[-0,46;0,00]`], [-0,171 \ `[-0,43;0,12]`], [+0,004 \ `[-0,31;0,30]`],
      [*F6* Luồng], [*-0,675* \ `[-0,80;-0,47]`], [*-0,687* \ `[-0,81;-0,50]`], [-0,434 \ `[-0,67;-0,20]`], [-0,323 \ `[-0,56;-0,07]`],
    )
  }
) <tab:spearman>

Theo @tab:spearman, số cổng điều khiển (`F3`) và số quan hệ luồng (`F6`) liên hệ mạnh nhất với sự suy giảm chất lượng của `9B`, trong khi số vai trò (`F4`) hầu như không gây sụt giảm. Các biến `F1`, `F2`, `F3`, `F6` có đa cộng tuyến cao ($rho = 0,61$–$0,93$; trong đó `F1`–`F2` $= 0,93$, `F1`–`F6` $= 0,89$, `F3`–`F6` $= 0,87$; ma trận đầy đủ tại *Bảng IV, Tài liệu bổ sung*), do đó tương quan Spearman phản ánh cụm độ phức tạp cấu trúc tổng hợp thay vì tác động đơn biến.

#figure(
  caption: [Phân tầng ngưỡng vận hành thực tế giữa 9B và 27B (N = 45)],
  placement: top,
  {
    set text(size: 7.4pt)
    table(
      columns: (auto, auto, auto, 1fr, 1fr),
      align: (left, left, center, center, center),
      inset: (x: 2.5pt, y: 3pt),
      stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 6 { (bottom: 0.8pt) } else { none },
      table.header[*Trục*][*Nhóm*][*N*][*9B (Q3 / Q5 / Good IR)*][*27B (Q3 / Q5 / Good IR)*],
      [*F3* \ Cổng], [Ít (`≤ 1`)], [16], [4,12 / 4,38 / *75%* (12/16)], [4,19 / 4,06 / *69%* (11/16)],
      [], [TB (`2–3`)], [15], [2,93 / 2,47 / *20%* (3/15)], [3,73 / 3,67 / *40%* (6/15)],
      [], [Nhiều (`≥ 4`)], [14], [2,07 / 1,79 / *0%* (0/14)], [3,43 / 3,50 / *36%* (5/14)],
      [*F1* \ Từ], [Ngắn (`≤ 80`)], [13], [4,08 / 4,23 / *77%* (10/13)], [4,08 / 3,85 / *62%* (8/13)],
      [], [TB (`81–160`)], [22], [2,86 / 2,73 / *23%* (5/22)], [3,91 / 4,09 / *59%* (13/22)],
      [], [Dài (`> 160`)], [10], [2,30 / 1,70 / *0%* (0/10)], [3,20 / 2,90 / *10%* (1/10)],
    )
  }
) <tab:thresholds>

#figure(
  kind: image,
  placement: top,
  caption: [Tỷ lệ `Good IR` (%) theo 3 vùng ngưỡng độ phức tạp (`F3` và `F1`).],
  {
    set text(size: 7.3pt)
    let zone-row(label, p9, p27) = {
      grid(
        columns: (5.8em, 1fr, 4.2em),
        gutter: 4pt,
        align: horizon,
        label,
        stack(
          spacing: 2pt,
          box(width: 100%, height: 5.5pt, fill: rgb("#edf2f7"), rect(width: p9 * 1%, height: 5.5pt, fill: rgb("#2b6cb0"))),
          box(width: 100%, height: 5.5pt, fill: rgb("#edf2f7"), rect(width: p27 * 1%, height: 5.5pt, fill: rgb("#718096"))),
        ),
        align(right)[#text(size: 6.6pt)[*#p9%* / #p27%]]
      )
    }
    rect(width: 100%, inset: 6pt, stroke: 0.5pt + rgb("#cbd5e0"), radius: 2pt)[
      #zone-row("F3 ≤ 1 cổng", 75, 69)
      #v(3pt)
      #zone-row("F3: 2–3 cổng", 20, 40)
      #v(3pt)
      #zone-row("F3 ≥ 4 cổng", 0, 36)
      #v(4pt)
      #line(length: 100%, stroke: 0.4pt + rgb("#cbd5e0"))
      #v(4pt)
      #zone-row("F1 ≤ 80 từ", 77, 62)
      #v(3pt)
      #zone-row("F1: 81–160 từ", 23, 59)
      #v(3pt)
      #zone-row("F1 > 160 từ", 0, 10)
    ]
  }
) <fig:zones>

Từ @tab:thresholds và @fig:zones, dữ liệu định hình 3 vùng vận hành thực tiễn:
1. *Vùng 1 (`F3 ≤ 1` cổng hoặc `F1 ≤ 80` từ):* `9B` đạt *75%–77% `Good IR`* (`Q3 > 4,0`, `Q5 > 4,2`), tương đương thậm chí nhỉnh hơn `27B` (`62%–69%`) với chi phí thấp hơn 10,6 lần.
2. *Vùng 2 (`2–3` cổng hoặc `81–160` từ):* `9B` giảm mạnh xuống `20%–23%`, trong khi `27B` đạt `40%–59%` — đây là vùng nâng cấp mô hình đem lại hiệu quả rõ nhất.
3. *Vùng 3 (`F3 ≥ 4` cổng hoặc `F1 > 160` từ):* `9B` đạt *0% `Good IR`*, còn `27B` giảm xuống `10%–36%` — cần con người kiểm tra hoặc chia nhỏ quy trình.

== Phân bố lỗi nghiêm trọng và ca thực tế (RQ1.3)

#figure(
  caption: [Phân bố 8 nhóm lỗi nghiêm trọng CE1–CE8 (N = 45)],
  placement: top,
  table(
    columns: (auto, 1fr, auto, auto, auto),
    align: (center, left, center, center, center),
    inset: (x: 4pt, y: 3pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 9 { (bottom: 0.8pt) } else { none },
    table.header[*Mã*][*Mô tả ngắn*][*9B* (VB)][*27B* (VB)][*Giảm*],
    [*CE1*], [Thiếu hoạt động bắt buộc], [10 (10)], [5 (5)], [-50%],
    [*CE2*], [Sai thứ tự hoạt động], [8 (8)], [6 (6)], [-25%],
    [*CE3*], [Sai cấu trúc rẽ nhánh `XOR`], [*19 (17)*], [*12 (11)*], [-37%],
    [*CE4*], [Sai cấu trúc song song `AND`], [*13 (13)*], [5 (5)], [-62%],
    [*CE5*], [Thiếu điều kiện quan trọng], [0 (0)], [1 (1)], [—],
    [*CE6*], [Sai vòng lặp / thoát lặp], [*9 (9)*], [1 (1)], [*-89%*],
    [*CE7*], [Sai hành vi kết thúc], [*8 (7)*], [1 (1)], [*-88%*],
    [*CE8*], [Sai vai trò đổi nghiệp vụ], [3 (3)], [1 (1)], [-67%],
    [*Tổng*], [*Tổng lượt lỗi toàn tập*], [*70*], [*32*], [*-54%*],
  )
) <tab:error-dist>

Phân bố lỗi tại @tab:error-dist cho thấy `27B` giảm 54% tổng lượt lỗi so với `9B` (`32` so với `70`), mạnh nhất ở lỗi vòng lặp `CE6` (`-89%`) và kết thúc `CE7` (`-88%`). Đối chiếu 2#sym.times 2 sau khi mở tên (*Bảng VIII, Tài liệu bổ sung*) ghi nhận: `13/45` văn bản cả hai cùng đạt `Good IR`, `9/45` chỉ `27B` đạt, *`2/45` chỉ `9B` đạt* (`doc-10.7`, `doc-10.8`), và `21/45` cả hai chưa đạt (điểm chi tiết 45 văn bản tại *Bảng IX, Tài liệu bổ sung*). Bốn ca tiêu biểu minh họa rõ kết quả:
- *`doc-10.1` (29 từ, 4 bước, 1 cổng):* Quy trình ngắn, cả `9B` và `27B` đạt tối đa (`Q1`, `Q2` đạt; `Q3=5`, `Q5=5`).
- *`doc-1.1` (159 từ, 11 bước, 5 cổng):* `9B` nhầm `XOR` thành `AND` (`CE3`) và thiếu `AND-join` đồng bộ trước bước lắp ráp (`CE4`) nên chỉ đạt `Q3=2, Q5=2`, còn `27B` đạt `Q3=4, Q5=5`.
- *`doc-10.8` (77 từ, 8 bước, 1 cổng):* `9B` đạt `Q3=5, Q5=5`, trong khi `27B` làm cô lập một hoạt động trên nhánh rẽ (`Q2` lỗi, `CE3`, `Q5=2`) — xác nhận trực tiếp rằng mô hình lớn hơn không phải đáp án chuẩn tuyệt đối @lauer2026bef4llm.
- *`doc-1.4` (220 từ, 11 bước, 1 cổng):* `27B` vượt qua toàn bộ kiểm tra kỹ thuật `Q1, Q2` nhưng vẫn xếp sai thứ tự nghiệp vụ (`CE2`, `Q3=2, Q5=2`) — minh chứng điển hình cho hiện tượng _đúng kỹ thuật nhưng sai hành vi_.

= Giả định, giới hạn và hướng phát triển

== Giả định thiết kế

Nghiên cứu đặt ba giả định tường minh: (*A1*) đánh giá năng lực gốc của `Qwen3.5-9B` ở cấu hình không tinh chỉnh, một lượt sinh, không tự sửa; (*A2*) dùng `Qwen3.5-27B` làm mốc đối chứng cùng họ để kiểm soát biến nhiễu kiến trúc nhưng không xem là đáp án chuẩn tuyệt đối; và (*A3*) chấm trực tiếp JSON IR và kiểm thử độc lập mô-đun dịch BPMN XML để tách sai sót mô hình khỏi cú pháp XML.

== Các giới hạn đã nhận diện

1. *Phạm vi dữ liệu hiện tại:* Số liệu thuộc giai đoạn chạy thử trên 45 văn bản PET tiếng Anh, chưa đủ để suy rộng cho mọi mô hình nhỏ hoặc tài liệu tiếng Việt nội bộ.
2. *Thẩm định con người và độ ổn định phép đo:* Điểm `Q3`–`Q5` và lỗi `CE1`–`CE8` hiện do mô hình chấm điểm ẩn danh thực hiện; cần bổ sung đánh giá độc lập từ chuyên gia BPMN và đo độ ổn định lặp lại của bộ chấm để hiệu chuẩn sai lệch hệ thống.
3. *Phân biệt hành vi và tính đúng đắn hình thức:* Phép kiểm tra `Q2` mới dừng ở dò đường đồ thị tĩnh (`START`#sym.arrow.r`END`), chưa chạy bộ kiểm chứng trạng thái Petri-net để chứng minh đầy đủ _Workflow Soundness_ @vanderaalst2011soundness.
4. *Đa cộng tuyến đặc trưng đầu vào:* `F1`, `F2`, `F3`, `F6` tương quan mạnh (`0,61`–`0,93`), nên tương quan Spearman chỉ mang tính quan sát thực nghiệm.

== Hướng phát triển (Future Work)

1. *Triển khai tập chính độc lập (_main study_):* Kiểm chứng lại 3 vùng ngưỡng trên tập văn bản độc lập với PET (như benchmark của Kourani và cộng sự @kourani2025evaluating cùng quy trình tiếng Việt nội bộ).
2. *Thẩm định chuyên gia và hiệu chuẩn Judge:* Thực hiện chấm chéo bởi chuyên gia BPMN (đo hệ số đồng thuận Cohen's $kappa$ / Krippendorff's $alpha$) và đo độ ổn định nội bộ của mô hình chấm điểm.
3. *Kiểm chứng hình thức và mở rộng họ mô hình:* Tích hợp bộ kiểm tra _Workflow Soundness_ trên BPMN XML xuất từ JSON IR và mở rộng đánh giá sang các họ mô hình nhỏ khác.
4. *Ứng dụng lựa chọn mô hình nội bộ:* Dùng 3 vùng ngưỡng `F3` / `F1` đã đo để thiết kế quy tắc phân bổ đơn giản (dùng `9B` cho quy trình ít nhánh, chuyển lên `27B` hoặc rà soát thủ công khi mật độ cổng cao).

= Kết luận

Báo cáo đã xây dựng và kiểm chứng thực nghiệm một *khung đánh giá cho mô hình ngôn ngữ nhỏ trong bài toán Text-to-BPMN*, xuất phát từ bài toán cân bằng chất lượng và chi phí khi tự triển khai xử lý tài liệu nội bộ. Bằng việc kết hợp cấu trúc JSON trung gian có dẫn chứng nguồn, tách biệt bộ dịch BPMN XML, đánh giá 5 chiều trọng tâm ngữ nghĩa – hành vi và áp dụng cơ chế chống thiên lệch _ẩn danh #sym.arrow.r cố định điểm SHA-256 #sym.arrow.r khoanh vùng khác biệt_, khung đã phân tách rõ năng lực của `Qwen3.5-9B` trên 45 văn bản PET v1.1. Kết quả cho thấy `9B` đáp ứng tốt và tiết kiệm hơn ~10 lần ở quy trình ngắn, ít rẽ nhánh (`F3 ≤ 1` cổng hoặc `F1 ≤ 80` từ), nhưng suy giảm mạnh khi nhiều cổng điều khiển hoặc có cấu trúc song song `AND` — tạo căn cứ định lượng rõ ràng cho việc lựa chọn mô hình và bố trí kiểm tra khi triển khai thực tế.
