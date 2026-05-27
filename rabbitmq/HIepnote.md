Ngắn gọn:

Rabbitmq

1. Cài đặt rabbitmq theo doc này, nhớ chọn chuẩn version
   ubuntu [rabbitmq.com/docs/install-debian](https://www.rabbitmq.com/docs/install-debian]
2. Cài đặt thêm plugin để xem giao diện: sudo rabbitmq-plugins enable rabbitmq_management
3. Các lệnh chạy service rabbit mq : service rabbitmq-server restart
4. Link xem giao diện: http://localhost:15672, tài khoản mk guest/guest
5. ĐỌc thêm các phần config ở file readme

FastAPI

1. Cài đặt fast api: pip install fastapi uvicorn pika
2. Chạy fast api: uvicorn main:app --reload --port 8000. `http://localhost:8000`.
3. ĐỌc them file fastapi_readme để check flow

Vũ việc cần làm:

1. Test, deploy mẫu ("viết service, viết nginx). 
2. có 2 file json fake. Viết script để call thử
3. sửa, cải tiến code nếu cần. nếu có thì Bổ sung file readme 
4. viết function lấy queue ( giả định là 1 cục service mới. Nếu còn thời gian thì viết thêm module odoo để lấy queue.
   Nhớ các queue trạng thái unpaid phải call lên shopee,tiktok lấy detail)
