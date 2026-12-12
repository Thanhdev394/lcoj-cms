# LCOJ-CMS

## Trang thai va gioi han an toan

Day la ban dang phat trien, **chua duoc xac minh tich hop dau-cuoi** tren
Ubuntu 24.04, WSL2, Windows hoac Themis.exe. Khong su dung cho ky thi that cho
den khi pipeline tich hop chay thanh cong va co nguoi kiem thu doc lap, dac
biet voi dinh dang log va cach Themis xu ly tep tai truong. Chi kiem thu cu
bo cac thanh phan doc lap trong workspace Debian. GitHub Actions duoc khai bao
nhung chua co ket qua chay trong phien nay.

Khong co bo cham CMS noi bo; diem phu thuoc hoan toan vao Themis. Co che phuc
hoi sau su co khong the suy ra chac chan Themis da nhan tep hay chua neu bridge
bi dung giua luc doi ten tep va xac nhan vao database. Trong truong hop do,
bridge giu cap thi sinh/bai o trang thai `preparing` va ghi canh bao `uncertain
delivery`; quan tri vien phai doi chieu thu cong truoc khi xu ly tiep. Khong
xoa database, log hoac tep nguon khi chua doi chieu. Kiem thu ngat dien, FIFO,
retry NTFS va tinh dung cua diem truoc khi van hanh.

## Cai dat de thu nghiem

Can Windows 10/11 voi WSL2 va Ubuntu 24.04; ma nguon LCOJ-CMS tai
`/opt/lcoj-cms`. Can mang de cai cac goi he dieu hanh va tai CMS. Trong Ubuntu:

```sh
cd /opt/lcoj-cms
sudo env CMS_DB_PASSWORD='change-db-password' CMS_RWS_PASSWORD='change-rws-password' CMS_ADMIN_PASSWORD='change-admin-password' bash core/install_web_only.sh
sudo /opt/cms-run/bin/python core/brand_dashboard.py --title 'KY THI CHON DOI TUYEN' --top-k 2
sudo /opt/cms-run/bin/python bridge/sync_task_skeletons.py --themis-dir /mnt/d/PhongThi/Themis
sudo /opt/cms-run/bin/python teacher-tools/gen_accounts.py --count 5 --contest-id 1 --server-url http://IP-LAN:8888
```

Thay IP, so luong va K bang gia tri thuc te; co the dung `--list danh_sach.xlsx`
hoac `--list danh_sach.csv` thay cho `--count`. Cong cu nhap tai khoan doi mat
khau neu chay lai; luu an toan phieu PDF va CSV sao luu, tranh cap phat phieu
cu. De dung logo rieng truyen them `--logo /duong/dan/logo.png`. Mo quan tri
CMS de xac minh thoi gian thi, danh sach bai, ngon ngu, ky thi va tai khoan.
Tep mau duoc sao chep va tuy bien lan cai dau; script cau hinh tu choi ghi de
cau hinh da sua. Tranh thay mat khau database bang cach chay lai installer voi
cau hinh cu: can dong bo mat khau trong PostgreSQL va cms.toml.

Ban phan phoi WSL `CMS-PhongThi` duoc import tu `D:\CMS-PhongThi.tar` hoac
tep cung thu muc voi script. Ban phan phoi phai co san `/opt/lcoj-cms` va cac
phu thuoc noi tren; repository nay khong tao san tep tar.

## Quy trinh thu nghiem ba buoc

1. Chay `windows-host/1_CAI_DAT_LAN_DAU.bat` voi quyen Administrator mot lan;
   kiem tra firewall, WSL va cau hinh da duoc cai ben trong distro.
2. Dua de vao `D:\PhongThi\Themis\Tasks`, dong bo de va tai khoan nhu tren,
   khoi dong Themis.exe, sau do chay `2_MO_PHONG_THI.bat` voi quyen
   Administrator. Thu nop bai, cham va kiem tra ca CMS lan bang diem TV.
3. Xuat ket qua bang
   `sudo /opt/cms-run/bin/python /opt/lcoj-cms/teacher-tools/export_results.py --contest-id 1 --top-k K --out /tmp/ket_qua.csv`;
   xu ly cac truong hop dong diem, roi chay `3_TAT_PHONG_THI.bat` de dong sach.

Neu khong co o D:, script mo phong thi dung o C: va truyen duong dan tuong ung
cho bridge; khi dong bo de thu cong can doi `--themis-dir` cho phu hop. Trang
quan tri chi lang nghe WSL loopback; truy cap `http://127.0.0.1:8889` tren
Windows phu thuoc WSL localhost forwarding. Mot Windows portproxy den IP mang
WSL khong the ket noi service chi nghe loopback, do do script khong mo cong
admin cho LAN. Xac minh localhost forwarding tren may that; khong mo admin ra
mang de khac phuc.

## Bao mat va bao tri

Chi dung mang LAN cach ly. Mac dinh ProctorHub khong co xac thuc, TLS, gioi
han toc do hay kiem chung nguon anh; may trong LAN co the mao danh, xem va gui
anh. `--token` bat buoc header `X-Proctor-Token` cho moi request (ke ca trang
va anh); trinh duyet can reverse proxy tin cay them header. Token qua HTTP
khong duoc ma hoa. Han che quyen, sao luu/co chinh sach xoa anh bang chung.
Heartbeat luu trong bo nho nen mat sau khi khoi dong lai. Khong su dung mat khau
mac dinh trong moi truong that.

## Kiem thu

Chay `python3 -m unittest discover -s tests -v`; can `openpyxl` va `fpdf2` de
chay kiem thu Excel/PDF. `tests/cms_http_smoke.py` va job `cms-integration`
trong workflow kiem tra CMS that, can Ubuntu 24.04, PostgreSQL va cac goi CMS.
Khong suy ra rang kiem thu nay da thanh cong chi vi tep workflow ton tai.

### Van hanh cham va luu bang chung

Bridge tu het han bai bi treo sau 300 giay (tuy chinh bang `--grade-timeout`),
ghi 0 diem kem ly do va chuyen tep lien quan vao `Submit/Logs/Archive`.
Log mo coi cung duoc luu tai day, can kiem tra thuong xuyen. Neu Themis tra log
rat muon sau khi da het han va bai tiep theo cung SBD/bai da duoc gui, ten log
khong chua ID CMS nen khong the phan biet chac chan: hay kiem tra thu cong cac
truong hop het han truoc khi su dung ket qua.

Dong bo de thi dat do chinh xac diem ky thi va bai thi thanh 2 chu so thap phan.
Cong cu xuat CSV tu choi xuat khi con bai cho cham; chi dung `--allow-pending`
neu chap nhan bang diem chua hoan chinh.

Proctor gioi han moi anh JPEG 1 MiB, moi may mot anh moi 5 giay va thu muc
bang chung 1 GiB (anh cu nhat se bi xoa). Co the dieu chinh voi
`--image-interval` (giay) va `--evidence-limit-mb`. Lich su canh bao JSONL
khong bi xoay vong va can duoc quan ly dung luong rieng.
