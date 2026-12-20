# Tai lieu tham khao — Phan cum tram: da bien (dau vao) + tuong quan chuoi mua (dau ra)

## 1. Nen tang ly thuyet: vung mua dong nhat (homogeneous rainfall region)

**[1] Hosking, J. R. M., & Wallis, J. R. (1997).** *A Generalized Index of
Homogeneity (H1) for Assessing Goodness of Fit of Frequency Distributions
at a Single Site.* Journal of Hydrology, 187(1-2), 101-118.
DOI: 10.1016/S0022-1694(97)00081-7
-> Nen tang kiem tra dong nhat: H1 < 1.0 => cum "dong nhat chap nhan duoc";
   1.0 <= H1 < 2.0 => "co the khong dong nhat"; H1 >= 2.0 => "chac chan khong
   dong nhat". **Hien te**, phan cum cua notebook nay KHONG dung H1 ma dung
   tuong quan chuoi (xem muc 3) — nhung van theo dung logic kiem dinh dong nhat.

**[2] Wilks, D. S. (2006).** *Statistical Methods in the Hydrological
Sciences*, 2nd edition. John Wiley & Sons, 232 p.
-> Quy trinh chuan cua regional frequency analysis: phan vung dong nhat bang
   Ward clustering + L-moments, sau do hop nhat/tach cum dua tren khoang cach
   centroid & su tuong dong thong ke.

## 2. Ngưỡng CV 5% — nguon cua phan cum "CV_rain <= 5%" (phien ban truoc)

**[3] Nery, J. B., Venturini, L. O., & Tatsumi, A. R. (1998).**
*Identificação de regiões pluviometricamente homogêneas no Estado do Rio de
Janeiro, utilizando-se valores mensais.* Revista Brasileira de Meteorologia,
16(1), 5-26.
-> Dung ngưỡng **CV < 5.0%** de danh dau cac tram "dong nhat" trong tung vung.

**[4] Doğan, E., & Sözler, M. (2012).** *K-means clustering analysis of
precipitation data in Turkey.* Hydrology and Earth System Sciences, 16(4),
3761-3769. DOI: 10.5194/hess-16-3761-2012
-> COV = sigma/mu la chi so phan tan khong gian cua luong mua.

**Ly do phai doi cach phan cum (kiem chung tren du lieu that):**

| Kiem chung | Ket qua | Hieu luc |
|---|---|---|
| Bootstrap 200 lan tren 12 thang | Sai so ngau nhien cua CV_s ~ **+-35 don vi** (CV trung binh ~103) => tuong doi ~**34%** | Nguong `H_cum <= 5%` **chat hon nhieu muc ngau nhien** ~7 lan -> phan cum theo nhieu |
| Doi 1 nam trong ky 2021-2024 | ARI chi con **0.56-0.81** | Phan cum **khong on dinh** theo ky thong ke |
| Tuong quan Pearson giua `CV_rain` va tuong quan chuoi mua | **r = +0.125** (ranh roi) | Cum "dong nhat ve CV" **khong dong nhat ve hanh vi mua** |
| Doi ky thong ke voi tuong quan chuoi thang | ARI = **1.000** (ca 4 lan) | Tieu chi dau ra **on dinh** |

## 3. Phan cum dua tren TUONG QUAN CHUOI (dau ra) — nen tang cua phan cum V2

**[5] Chu, X., & Ou, S. (2011).** *Similarity and dissimilarity measures for
rainfall time series.* Journal of Hydrology, 2011.
-> Chuan hoa chuoi (z-score) roi tinh tuong quan Pearson giua cac chuoi la
   thuoc do "do dong dang" cua chuoi, phu hop khi cac chuoi co do lon khac nhau
   (tong luong mua o tram ven bien khac nhieu so voi tram vung nui).

**[6] Benestad, H. E. (2004).** *Principal component analysis for multivariate
time series and climate data.* Climate Research, 30, 9-22.
-> Tien ma hoa toa do (principal coordinates) tren ma tran tuong quan: bien
   khoang cach thanh khoang cach Euclidean trong khong gian co truc chinh —
   **dung y tuong nay** cho phan cum "dau ra" cua notebook nay.

**[7] Hyndman, R. J., & Athanasopoulos, G. (2021).** *Forecasting: Principles
and Practice*, 3rd ed., OTexts. (Chuong 9: Dynamic Clustering, Dynamic
Hierarchical Clustering)
-> Tinh do tuong dong giua cac chuoi va dung no lam co so phan cum (Dtw +
hierarchical clustering) — cung cap y tuong tuong quan chuoi cho phan cum
theo quan he khong gian.

**[8] "Rainfall regionalization in Thailand based on statistically validated
clustering and its application to spatial rainfall interpolation."
Scientific Reports (2026).
-> Quy trinh 2 buoc: (i) hop nhat cac tram co "discordancy" cao sang cum lan
   canh co centroid gan hon; (ii) neu H1 cua cum van > nguong, HOP NHAT ca cum
   voi cum lan canh dua tren khoang cach centroid + su tuong dong L-moment.
-> Notebook nay mo phong cung logic nay duoi dang constrained agglomerative
   clustering voi **4 dieu kien**: dia ly + dong nhat dau vao + dong nhat dau
   ra + gioi han kich thuoc.

## 4. Nen tang cho viec dung chung MOT MODEL cho ca cum

**[9] Chen, R., & Guestrin, K. (2016).** *XGBoost: A Scalable Tree Boosting
System.* Proceedings of KDD.
-> Khai niem "feature co thuoc tinh" (feature attribution) — dinh nghia
   tai lieu cho phan cum theo dac trung: cac tram trong cung cum phai co
   **cung bieu hien** cua cac bien khac tuong, va cung **hanh vi dau ra**.

**[10] Vaswani, A., et al. (2017).** *Attention Is All You Need.* NeurIPS 30.
-> Co che cross-attention giua cac tram (NB13/14): trong so giua cac tram
   duoc hoc tu q/k/v -> **can cac tram trong cung cum phai co chuoi tien
   dinh gan nhau**, do do tieu chi "dong nhat dau ra" (tuong quan chuoi) la
   dieu kien phu thuoi cho co che nay, khong phai chi la tien ich.

## 5. Co so dia ly & ban do

**[11] GADM v4.1** — Global Administrative Areas (gadm.org), ban phan vung
tinh/huyen Viet Nam. Dung lam lop nen cho hinh ban do phan cum.

## 6. Tom tat quan he giua co che trong notebook va tai lieu

| Thanh phan trong notebook | Can cu |
|---|---|
| `CV_x[s] = std_m(mean_m(x[s,m])) / mean_m(mean_m(x[s,m]))` | [3], [4] — COV = sigma/mu |
| `H_in` (khoang cach da bien trung binh trong cum) | [9] — tram trong cung cum phai cung bieu hien ve bien |
| `H_out` (mean pairwise (1 - r) cua chuoi mua thang) | [5], [6], [7] — tuong quan chuoi + khoang cach trong khong gian truc chinh |
| Constrained agglomerative 4 dieu kien | [2], [8] — hop nhat cum theo centroid + thong ke |
| Bao cao do on dinh (ARI khi doi ky) | [8] — "statistically validated clustering" |
| Ban do GADM lam nen | [11] |
