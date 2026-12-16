# Bản sao riêng VietMusicGraph V2

[`vmg-v2-002.tar.gz`](vmg-v2-002.tar.gz) chứa toàn bộ snapshot đồ thị V2 đã sửa hồ sơ MCK, gồm 36.693 nút và 60.584 quan hệ. Gói có `preview.json`, `nodes.csv`, `edges.csv`, thống kê, báo cáo đối chiếu và manifest có SHA-256.

Giải nén từ thư mục gốc của repo để tạo `data/runs/vmg-v2-002`.

```sh
tar -xzf data/backups/vmg-v2-002.tar.gz
```

Khi chạy Atlas, đặt `VMG_APP_G0_SNAPSHOT` trỏ đến thư mục vừa giải nén. Gói này dùng để sao lưu trong repo GitHub riêng tư. Bản xuất Wikipedia kèm ghi công nằm ở [data/exports/vmg-v2-wikipedia](../exports/vmg-v2-wikipedia/README.md).
