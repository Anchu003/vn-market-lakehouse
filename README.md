# VN Market Lakehouse

Pipeline dữ liệu trên AWS giúp công ty tư vấn tài sản cá nhân so sánh **vàng, USD và cổ phiếu** tại Việt Nam bằng số liệu thay vì cảm tính.

> Dự án cuối khóa Data Engineering. Dữ liệu là dữ liệu công khai thực tế. Không phải lời khuyên đầu tư.

## 1. Bài toán kinh doanh

**Doanh nghiệp (giả lập):** một công ty tư vấn tài sản cá nhân tại Việt Nam. Khách hàng thường hỏi: *"Tôi nên giữ vàng, USD hay cổ phiếu?"*

**Vấn đề hiện tại**

| Câu hỏi doanh nghiệp chưa trả lời được | Vì sao khó |
|---|---|
| Vàng trong nước đang đắt hơn thế giới bao nhiêu? Mức đó có bất thường không? | Giá nội địa (VND/chỉ) và giá thế giới (USD/ounce) nằm ở các nguồn, đơn vị khác nhau |
| Giữ vàng, USD hay cổ phiếu thì hiệu quả và rủi ro thế nào theo thời gian? | Mỗi loại một nguồn, khác định dạng và múi giờ |
| Chi phí đổi USD (chênh lệch mua/bán) biến động ra sao? | Vietcombank chỉ hiển thị tỷ giá **hiện tại**, không có lịch sử |

**Điểm mấu chốt:** nhiều nguồn chỉ công bố giá *hiện tại*. Ai cũng xem được giá hôm nay, nhưng không có lịch sử để biết "mức này cao hay thấp". Pipeline này thu thập đều đặn và lưu lại lịch sử đó.

## 2. Giải pháp

| | Nội dung |
|---|---|
| **Input** | Giá vàng PNJ (JSON), tỷ giá Vietcombank (XML), giá vàng thế giới và giá cổ phiếu/ETF từ Yahoo Finance |
| **Processing** | Thu thập → lưu nguyên bản → làm sạch, đổi múi giờ, thống nhất đơn vị, loại trùng → kết hợp theo ngày |
| **Output (Gold)** | `gold_premium_daily`, `asset_performance`, `fx_spread_daily`, `daily_market_brief` |
| **Insights** | [điền sau khi có kết quả: ví dụ premium hiện tại ở phân vị nào so với lịch sử] |
| **Business value** | Khuyến nghị phân bổ tài sản dựa trên số liệu, không cần mở nhiều trang web |

## 3. Kiến trúc

```mermaid
flowchart LR
  A[Vietcombank XML] --> L
  B[PNJ JSON] --> L
  C[Yahoo Finance] --> L
  L[Ingest Python / Lambda] --> BR[(S3 Bronze)]
  BR --> G1[Glue job] --> SI[(S3 Silver - Parquet)]
  SI --> G2[Glue job] --> GO[(S3 Gold)]
  GO --> AT[Athena] --> D[Dashboard]
```

| Tầng | Vai trò |
|---|---|
| Bronze | Dữ liệu gốc, giữ nguyên, không sửa (JSON/XML), phân vùng theo ngày |
| Silver | Dữ liệu sạch: đúng kiểu, đúng múi giờ, đã loại trùng (Parquet) |
| Gold | Bảng tổng hợp phục vụ trả lời câu hỏi kinh doanh |

Hạ tầng được định nghĩa bằng **Terraform** (thư mục `infra/`).

## 4. Tiến độ

| Hạng mục | Trạng thái |
|---|---|
| Hạ tầng S3, Budget cảnh báo (Terraform) | Xong |
| Thu thập dữ liệu → Bronze | Xong (chạy thủ công) |
| Bronze → Silver (Parquet) | Xong (chạy bằng script local) |
| Bảng Athena trên Silver | Xong |
| Thu thập tự động theo lịch (Lambda + EventBridge) | Đang thực hiện |
| Glue job Bronze→Silver, Silver→Gold | Đang thực hiện |
| Bảng Gold + truy vấn Athena | Chưa làm |
| Dashboard | Chưa làm |

## 5. Công thức chính

Quy đổi giá vàng thế giới sang VND/lượng (1 lượng = 37,5 g, 1 ounce troy = 31,1035 g):

```
Giá thế giới quy đổi = Giá USD/ounce × Tỷ giá USD/VND × (37,5 / 31,1035)
Premium (%) = (Giá trong nước − Giá thế giới quy đổi) / Giá thế giới quy đổi
```

## 6. Quyết định kỹ thuật và hạn chế

- **Bronze không sửa:** mỗi lần chạy ghi một file mới, việc loại trùng làm ở Silver. Nhờ vậy khi nguồn đổi định dạng vẫn tái xử lý được.
- **Nguồn dữ liệu:** SJC và TCBS bị Cloudflare chặn truy cập tự động nên không dùng. Thư viện `vnstock` đang bị PyPI cách ly nên ta gọi API trực tiếp.
- **Yahoo Finance là API không chính thức:** chỉ phù hợp cho mục đích học tập.
- **`GC=F` là hợp đồng vàng tương lai**, chỉ gần đúng giá giao ngay.
- **Đơn vị giá PNJ:** [điền sau khi đối chiếu với trang giavang.pnj.com.vn].
- **Chi phí:** dữ liệu cỡ vài MB, dùng dịch vụ serverless, có Budget cảnh báo.

## 7. Cách chạy

Yêu cầu: tài khoản AWS, AWS CLI v2.32+, Terraform, Python 3.12.

```bash
git clone https://github.com/Anchu003/vn-market-lakehouse.git
cd vn-market-lakehouse
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

aws login --profile vn-market-lakehouse --region ap-southeast-2
export AWS_PROFILE=vn-market-lakehouse

cd infra
echo 'alert_email = "email_cua_ban@example.com"' > terraform.tfvars
terraform init && terraform apply
cd ..

python ingest/ingest.py all --range 5y   # lần đầu lấy lịch sử
python ingest/transform.py
```

Sau đó truy vấn trong Athena (workgroup `vn-market`, database `vn_market`).

## 8. Cấu trúc thư mục

```
infra/      Terraform: S3, Glue Catalog, Athena, Budget
ingest/     Thu thập (ingest.py) và làm sạch (transform.py)
docs/       Ảnh chụp, sơ đồ
```

## 9. Nguồn dữ liệu

Vietcombank (tỷ giá), PNJ (giá vàng), Yahoo Finance (cổ phiếu, vàng thế giới). Dữ liệu thuộc về các bên cung cấp, chỉ dùng cho mục đích học tập.