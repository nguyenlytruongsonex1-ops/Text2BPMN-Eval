#import "@preview/charged-ieee:0.1.4": ieee

#show: ieee.with(
  title: [Phụ lục số liệu thực nghiệm: Đánh giá mô hình ngôn ngữ nhỏ trong Text-to-BPMN],
  abstract: [
    Tài liệu này tổng hợp toàn bộ bảng số liệu định lượng và dữ liệu thô từ giai đoạn chạy thử trên 45 văn bản PET v1.1 (90 bản cấu trúc JSON trung gian của `Qwen3.5-9B` và `Qwen3.5-27B`; mã cố định điểm SHA-256: `3cfd499aaa7a4b5d...4c087c01`). Mã nguồn và dữ liệu gốc được lưu trữ tại: #link("https://github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval")[github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval].
  ],
  authors: (
    (
      name: "Nguyễn Lý Trường Sơn – MSHV: 26848192",
      department: [GVHD: TS Nguyễn Thanh Bình],
      email: link("https://github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval")[github.com/nguyenlytruongsonex1-ops/Text2BPMN-Eval],
    ),
  ),
  index-terms: ("Số liệu Thực nghiệm", "PET v1.1", "Qwen3.5-9B", "Qwen3.5-27B", "Text-to-BPMN"),
  paper-size: "a4",
  figure-supplement: [Fig.],
)

#set text(font: "Libertinus Serif", lang: "vi")
#show raw: set text(font: "Courier New")

= Hồ sơ năng lực và độ nhạy (N = 45)

#figure(
  caption: [Tổng hợp 5 chiều, thành phần S1–S5, Good IR, Uncertain, chi phí và độ trễ],
  placement: none,
  table(
    columns: (1fr, auto, auto),
    align: (left, center, center),
    inset: (x: 4pt, y: 2.8pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 16 { (bottom: 0.8pt) } else { none },
    table.header[*Chỉ số*][*Qwen3.5-9B*][*Qwen3.5-27B*],
    [Q1 – Hợp lệ kỹ thuật], [75,6% (34/45)], [100,0% (45/45)],
    [Q2 – Cú pháp đồ thị], [57,8% (26/45)], [84,4% (38/45)],
    [*Q3 – Ngữ nghĩa (Mean)*], [*3,09*], [*3,80*],
    [  S1 – Đủ hoạt động], [4,18], [4,38],
    [  S2 – Không bịa bước], [4,04], [4,51],
    [  S3 – Đúng điều kiện], [3,42], [4,27],
    [  S4 – Đúng vai trò], [4,00], [4,47],
    [  S5 – Đúng trình tự], [3,18], [3,84],
    [Q4 – Dễ đọc – dễ hiểu], [3,42], [4,20],
    [*Q5 – Hành vi Fidelity (Mean)*], [*2,93*], [*3,76*],
    [Good IR (ngưỡng Q3 ≥ 3)], [33,3% (15/45)], [48,9% (22/45)],
    [*Good IR (ngưỡng Q3 ≥ 4)*], [*33,3% (15/45)*], [*48,9% (22/45)*],
    [Good IR (ngưỡng Q3 ≥ 5)], [17,8% (8/45)], [31,1% (14/45)],
    [Uncertain (tách biệt)], [11,1% (5/45)], [42,2% (19/45)],
    [Chi phí sinh (45 VB)], [\$0,0180], [\$0,1911],
    [Độ trễ trung vị / lượt], [2,66s], [27,42s],
  )
)

#figure(
  caption: [Điểm trung bình theo 5 cấu trúc BPMN],
  placement: none,
  table(
    columns: (1fr, auto, auto, auto),
    align: (left, center, center, center),
    inset: (x: 4pt, y: 3pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 5 { (bottom: 0.8pt) } else { none },
    table.header[*Cấu trúc BPMN*][*9B (n)*][*27B (n)*][*Δ (9B − 27B)*],
    [Đa vai trò], [3,89 (44)], [4,35 (43)], [-0,46],
    [Tuần tự], [3,64 (45)], [4,22 (45)], [-0,58],
    [Rẽ nhánh `XOR`], [2,79 (38)], [3,76 (38)], [-0,97],
    [Vòng lặp], [2,57 (14)], [4,08 (13)], [-1,51],
    [*Song song `AND`*], [*1,89 (9)*], [*3,80 (10)*], [*-1,91*],
  )
)

= Đặc trưng đầu vào, tương quan và ngưỡng

#figure(
  caption: [Thống kê mô tả 6 đặc trưng đầu vào F1–F6 (N = 45)],
  placement: none,
  table(
    columns: (1fr, auto, auto, auto, auto),
    align: (left, center, center, center, center),
    inset: (x: 3pt, y: 3pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 6 { (bottom: 0.8pt) } else { none },
    table.header[*Đặc trưng*][*TB*][*Min*][*Max*][*Hiện diện*],
    [F1 (Số từ)], [151,4], [29], [696], [45/45 (100,0%)],
    [F2 (Số hoạt động)], [11,2], [3], [42], [45/45 (100,0%)],
    [F3 (Số cổng XOR/AND)], [2,8], [0], [11], [37/45 (82,2%)],
    [F4 (Số vai trò)], [4,8], [1], [14], [45/45 (100,0%)],
    [F5 (Tín hiệu lặp)], [0,3], [0], [1], [13/45 (28,9%)],
    [F6 (Số luồng)], [15,0], [2], [61], [45/45 (100,0%)],
  )
)

#figure(
  caption: [Ma trận đa cộng tuyến Spearman giữa F1–F6 (N = 45)],
  placement: none,
  {
    set text(size: 7.2pt)
    table(
      columns: (auto, 1fr, 1fr, 1fr, 1fr, 1fr, 1fr),
      align: (left, center, center, center, center, center, center),
      inset: (x: 2.5pt, y: 3pt),
      stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 6 { (bottom: 0.8pt) } else { none },
      table.header[*Biến*][*F1*][*F2*][*F3*][*F4*][*F5*][*F6*],
      [*F1*], [1,00], [0,93], [0,64], [0,70], [0,42], [0,89],
      [*F2*], [0,93], [1,00], [0,61], [0,75], [0,31], [0,89],
      [*F3*], [0,64], [0,61], [1,00], [0,29], [0,50], [0,87],
      [*F4*], [0,70], [0,75], [0,29], [1,00], [0,19], [0,57],
      [*F5*], [0,42], [0,31], [0,50], [0,19], [1,00], [0,46],
      [*F6*], [0,89], [0,89], [0,87], [0,57], [0,46], [1,00],
    )
  }
)

#figure(
  caption: [Tương quan Spearman ($rho$, 95% CI) với Q3 và Q5 (N = 45)],
  placement: none,
  {
    set text(size: 6.8pt)
    table(
      columns: (auto, 1fr, 1fr, 1fr, 1fr),
      align: (left, center, center, center, center),
      inset: (x: 1.5pt, y: 2.8pt),
      stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 6 { (bottom: 0.8pt) } else { none },
      table.header[*Biến*][*9B · Q3*][*9B · Q5*][*27B · Q3*][*27B · Q5*],
      [*F1*], [-0,599 \ `[-0,74,-0,36]`], [*-0,625* \ `[-0,77,-0,41]`], [-0,430 \ `[-0,64,-0,18]`], [-0,335 \ `[-0,58,-0,05]`],
      [*F2*], [-0,542 \ `[-0,72,-0,30]`], [-0,570 \ `[-0,75,-0,34]`], [-0,354 \ `[-0,60,-0,06]`], [-0,317 \ `[-0,57,-0,06]`],
      [*F3*], [*-0,690* \ `[-0,80,-0,50]`], [*-0,688* \ `[-0,83,-0,48]`], [-0,405 \ `[-0,63,-0,14]`], [-0,288 \ `[-0,54,-0,03]`],
      [*F4*], [-0,152 \ `[-0,42,0,17]`], [-0,296 \ `[-0,53,-0,00]`], [-0,030 \ `[-0,32,0,27]`], [-0,086 \ `[-0,36,0,22]`],
      [*F5*], [-0,337 \ `[-0,54,-0,10]`], [-0,226 \ `[-0,46,0,00]`], [-0,171 \ `[-0,43,0,12]`], [+0,004 \ `[-0,31,0,30]`],
      [*F6*], [*-0,675* \ `[-0,80,-0,47]`], [*-0,687* \ `[-0,81,-0,50]`], [-0,434 \ `[-0,67,-0,20]`], [-0,323 \ `[-0,56,-0,07]`],
    )
  }
)

#figure(
  caption: [Phân tầng ngưỡng vận hành theo F3 (cổng) và F1 (từ)],
  placement: none,
  table(
    columns: (auto, auto, auto, 1fr, 1fr),
    align: (left, left, center, center, center),
    inset: (x: 2.5pt, y: 2.8pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 6 { (bottom: 0.8pt) } else { none },
    table.header[*Trục*][*Nhóm*][*N*][*9B (Q3/Q5/Good)*][*27B (Q3/Q5/Good)*],
    [*F3*], [Ít (≤ 1)], [16], [4,12 / 4,38 / *75%* (12)], [4,19 / 4,06 / *69%* (11)],
    [], [TB (2–3)], [15], [2,93 / 2,47 / *20%* (3)], [3,73 / 3,67 / *40%* (6)],
    [], [Nhiều (≥ 4)], [14], [2,07 / 1,79 / *0%* (0)], [3,43 / 3,50 / *36%* (5)],
    [*F1*], [Ngắn (≤ 80)], [13], [4,08 / 4,23 / *77%* (10)], [4,08 / 3,85 / *62%* (8)],
    [], [TB (81–160)], [22], [2,86 / 2,73 / *23%* (5)], [3,91 / 4,09 / *59%* (13)],
    [], [Dài (> 160)], [10], [2,30 / 1,70 / *0%* (0)], [3,20 / 2,90 / *10%* (1)],
  )
)

= Phân bố lỗi và ma trận đối chiếu 2#sym.times 2

#figure(
  caption: [Phân bố 8 nhóm lỗi nghiêm trọng CE1–CE8 (N = 45)],
  placement: none,
  table(
    columns: (auto, 1fr, auto, auto, auto),
    align: (center, left, center, center, center),
    inset: (x: 3.5pt, y: 2.8pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 9 { (bottom: 0.8pt) } else { none },
    table.header[*Mã*][*Mô tả*][*9B* (VB)][*27B* (VB)][*Giảm*],
    [*CE1*], [Thiếu hoạt động], [10 (10)], [5 (5)], [-50%],
    [*CE2*], [Sai thứ tự], [8 (8)], [6 (6)], [-25%],
    [*CE3*], [Sai rẽ nhánh `XOR`], [*19 (17)*], [*12 (11)*], [-37%],
    [*CE4*], [Sai song song `AND`], [*13 (13)*], [5 (5)], [-62%],
    [*CE5*], [Thiếu điều kiện], [0 (0)], [1 (1)], [—],
    [*CE6*], [Sai vòng lặp], [*9 (9)*], [1 (1)], [*-89%*],
    [*CE7*], [Sai kết thúc], [*8 (7)*], [1 (1)], [*-88%*],
    [*CE8*], [Sai vai trò], [3 (3)], [1 (1)], [-67%],
    [*Tổng*], [*Tổng lượt lỗi*], [*70*], [*32*], [*-54%*],
  )
)

#figure(
  caption: [Ma trận đối chiếu Good IR 2×2 giữa 9B và 27B (N = 45)],
  placement: none,
  table(
    columns: (auto, auto, 1fr),
    align: (left, center, left),
    inset: (x: 3.5pt, y: 3pt),
    stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 4 { (bottom: 0.8pt) } else { none },
    table.header[*Nhóm*][*Số VB*][*Danh sách Doc ID*],
    [*Cả hai đạt*], [13/45], [doc-3.1, doc-3.3, doc-3.5, doc-3.7, doc-3.8, doc-6.2, doc-8.1, doc-9.3, doc-10.1, doc-10.5, doc-10.6, doc-10.12, doc-10.13],
    [*Chỉ 27B đạt*], [9/45], [doc-1.1, doc-3.6, doc-5.1, doc-5.2, doc-5.4, doc-8.2, doc-9.2, doc-9.4, doc-10.14],
    [*Chỉ 9B đạt*], [2/45], [doc-10.7, doc-10.8],
    [*Chưa đạt*], [21/45], [doc-1.2, doc-1.3, doc-1.4, doc-2.1, doc-2.2, doc-3.2, doc-4.1, doc-5.3, doc-6.1, doc-6.3, doc-6.4, doc-7.1, doc-8.3, doc-9.1, doc-9.5, doc-10.2, doc-10.3, doc-10.4, doc-10.9, doc-10.10, doc-10.11],
  )
)

#pagebreak()
#set page(columns: 1)

= Số liệu chi tiết toàn bộ 45 văn bản PET v1.1

#text(size: 8pt)[Quy ước cột: `Đ` = Đạt, `L` = Lỗi; điểm `Q3/Q4/Q5` thang 1–5; dấu `*` biểu thị có nhãn `Uncertain`; `—` = không có lỗi `CE`.]

#figure(
  caption: [Bảng điểm chi tiết 45 văn bản PET v1.1 (9B và 27B, SHA-256 đã cố định)],
  placement: none,
  {
    set text(size: 6.9pt)
    table(
      columns: (auto, auto, auto, auto, auto, auto, auto, auto, auto, 1fr, auto, auto, 1fr),
      align: (left, right, right, right, right, center, right, center, center, left, center, center, left),
      inset: (x: 2.5pt, y: 2.2pt),
      stroke: (x, y) => if y == 0 { (top: 0.8pt, bottom: 0.5pt) } else if y == 45 { (bottom: 0.8pt) } else { (bottom: 0.2pt + rgb("#e2e8f0")) },
      table.header[*Doc ID*][*F1*][*F2*][*F3*][*F4*][*F5*][*F6*][*9B Q1/Q2*][*9B Q3/4/5*][*9B CE*][*27B Q1/Q2*][*27B Q3/4/5*][*27B CE*],
      [`doc-1.1`], [159], [11], [5], [5], [1], [19], [L/L], [2/3/2], [CE3,CE4], [Đ/Đ], [4/5/5\*], [—],
      [`doc-1.2`], [100], [10], [5], [3], [0], [15], [Đ/L], [2/2/2], [CE1,CE4,CE6], [Đ/Đ], [3/4/3\*], [CE1,CE4],
      [`doc-1.3`], [164], [11], [2], [8], [0], [14], [Đ/L], [2/2/1], [CE4,CE1,CE6], [Đ/Đ], [4/4/3\*], [CE3],
      [`doc-1.4`], [220], [11], [1], [4], [0], [12], [Đ/L], [2/2/1], [CE4,CE2,CE3,CE7], [Đ/Đ], [2/4/2], [CE2],
      [`doc-2.1`], [696], [42], [11], [12], [1], [61], [L/L], [2/2/1], [CE4,CE6,CE3,CE2], [Đ/Đ], [4/4/4], [CE1],
      [`doc-2.2`], [651], [31], [9], [8], [1], [48], [Đ/L], [3/3/2], [CE8,CE7], [Đ/Đ], [3/3/2], [CE8,CE4,CE2],
      [`doc-3.1`], [104], [11], [0], [6], [0], [10], [Đ/Đ], [4/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-3.2`], [76], [6], [3], [2], [0], [10], [Đ/Đ], [3/4/3], [CE4], [Đ/Đ], [3/4/2], [CE4],
      [`doc-3.3`], [71], [7], [2], [4], [1], [10], [Đ/Đ], [4/4/4], [—], [Đ/Đ], [4/4/5\*], [—],
      [`doc-3.5`], [154], [17], [3], [7], [1], [19], [Đ/Đ], [4/5/4\*], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-3.6`], [103], [9], [4], [1], [1], [13], [Đ/Đ], [2/2/2], [CE4,CE6], [Đ/Đ], [4/4/5\*], [—],
      [`doc-3.7`], [88], [6], [0], [4], [0], [5], [Đ/Đ], [5/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-3.8`], [98], [10], [2], [5], [0], [12], [Đ/Đ], [5/5/5\*], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-4.1`], [668], [36], [3], [14], [0], [43], [Đ/Đ], [3/4/2], [CE4,CE2], [Đ/L], [2/3/2], [CE1,CE3],
      [`doc-5.1`], [83], [6], [3], [4], [0], [11], [Đ/Đ], [4/4/2], [CE4], [Đ/Đ], [5/5/5], [—],
      [`doc-5.2`], [84], [7], [2], [6], [0], [9], [L/Đ], [3/3/2], [CE6,CE7], [Đ/Đ], [5/5/5], [—],
      [`doc-5.3`], [198], [16], [4], [8], [0], [24], [L/L], [2/2/1], [CE2,CE7,CE1,CE8], [Đ/L], [3/3/3], [CE7],
      [`doc-5.4`], [235], [10], [4], [5], [1], [15], [Đ/L], [3/3/3], [CE3], [Đ/Đ], [4/4/5\*], [—],
      [`doc-6.1`], [424], [29], [6], [14], [1], [42], [Đ/L], [2/3/2], [CE1,CE3], [Đ/Đ], [4/5/4\*], [CE5],
      [`doc-6.2`], [56], [5], [0], [2], [0], [4], [Đ/Đ], [5/5/5], [—], [Đ/Đ], [4/4/4\*], [—],
      [`doc-6.3`], [156], [9], [1], [6], [1], [11], [Đ/Đ], [2/4/2], [CE3,CE1], [Đ/L], [3/3/3\*], [CE2],
      [`doc-6.4`], [190], [13], [7], [9], [1], [25], [Đ/L], [2/2/2], [CE1,CE3], [Đ/Đ], [3/3/2], [CE2,CE3],
      [`doc-7.1`], [57], [7], [2], [4], [0], [8], [Đ/Đ], [3/4/2], [CE3,CE6], [Đ/L], [4/4/4\*], [—],
      [`doc-8.1`], [47], [5], [0], [2], [0], [4], [Đ/Đ], [4/5/5\*], [—], [Đ/Đ], [4/5/4\*], [—],
      [`doc-8.2`], [88], [9], [3], [3], [1], [16], [Đ/Đ], [2/2/2], [CE3], [Đ/Đ], [4/4/5\*], [—],
      [`doc-8.3`], [87], [6], [2], [2], [1], [7], [Đ/L], [2/2/2\*], [CE3], [Đ/L], [2/2/2], [CE1,CE4,CE6],
      [`doc-9.1`], [150], [10], [6], [3], [0], [24], [L/L], [2/3/2], [CE2,CE3,CE7], [Đ/Đ], [2/3/2], [CE1,CE4],
      [`doc-9.2`], [98], [10], [4], [3], [0], [15], [L/L], [1/1/1], [CE4,CE6], [Đ/Đ], [5/5/5\*], [—],
      [`doc-9.3`], [81], [9], [0], [5], [0], [8], [Đ/Đ], [5/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-9.4`], [98], [10], [0], [6], [0], [9], [L/Đ], [4/4/5], [CE8], [Đ/Đ], [5/5/5], [—],
      [`doc-9.5`], [117], [10], [6], [2], [1], [21], [L/L], [2/3/2], [CE1,CE2,CE4,CE6], [Đ/L], [2/2/2], [CE2],
      [`doc-10.1`], [29], [4], [1], [2], [0], [4], [Đ/Đ], [5/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-10.2`], [242], [18], [5], [5], [0], [23], [L/L], [2/2/2], [CE1,CE6,CE2], [Đ/Đ], [3/4/2], [CE3,CE2],
      [`doc-10.3`], [130], [11], [2], [4], [0], [14], [Đ/L], [2/2/1], [CE3,CE4], [Đ/Đ], [3/4/3\*], [CE3],
      [`doc-10.4`], [118], [10], [1], [5], [0], [11], [L/Đ], [3/3/3], [CE3], [Đ/Đ], [3/4/3\*], [CE3],
      [`doc-10.5`], [43], [5], [0], [2], [0], [4], [Đ/Đ], [4/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-10.6`], [30], [4], [1], [2], [0], [4], [Đ/Đ], [5/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-10.7`], [69], [8], [1], [5], [0], [8], [Đ/Đ], [4/4/4\*], [—], [Đ/Đ], [3/4/2\*], [CE3],
      [`doc-10.8`], [77], [8], [1], [4], [0], [9], [Đ/Đ], [5/5/5], [—], [Đ/L], [3/4/2\*], [CE3],
      [`doc-10.9`], [86], [8], [3], [2], [0], [11], [Đ/L], [2/2/2], [CE1,CE3], [Đ/Đ], [3/4/3], [CE3],
      [`doc-10.10`], [107], [10], [2], [6], [0], [12], [Đ/Đ], [3/4/3], [CE1,CE3], [Đ/Đ], [4/5/4\*], [CE3],
      [`doc-10.11`], [72], [9], [2], [3], [0], [10], [Đ/L], [2/3/2], [CE3,CE7], [Đ/Đ], [3/4/2], [CE3],
      [`doc-10.12`], [51], [5], [1], [3], [0], [5], [Đ/Đ], [4/4/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-10.13`], [39], [3], [0], [2], [0], [2], [Đ/Đ], [5/5/5], [—], [Đ/Đ], [5/5/5], [—],
      [`doc-10.14`], [117], [10], [5], [6], [0], [14], [L/L], [2/2/1], [CE3,CE2,CE4,CE7], [Đ/Đ], [4/5/5\*], [—],
    )
  }
)
