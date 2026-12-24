# Oracle ortamına geçiş

Bu asistanı 200 tablolu ve kişisel veri içeren bir Oracle ortamına taşısaydım, soru → SQL → cevap akışını korurdum. Üretimde önceliğim, her kullanıcının yalnızca kendi işi için görmesi gereken veriye erişmesi olurdu.

**Güvenlik.** Asistan için ayrı bir veritabanı hesabı açar, bu hesaba yalnızca onaylı raporlama görünümlerinde okuma yetkisi verirdim. E-posta ve telefon gibi alanları bu görünümlere koymazdım. Üretilen SQL’i çalıştırmadan önce tek bir okuma sorgusu olduğunu ve yalnızca izinli nesnelere eriştiğini kontrol ederdim.

**Yetkilendirme.** Kullanıcının kimliğini ve rolünü uygulamada doğrulardım. Örneğin bölge yöneticisi yalnızca kendi bölgesindeki siparişleri görebilirdi. Bu satır kısıtını veritabanında, doğrulanmış kullanıcı bağlamına göre uygulatırdım. Sorgu kaydında kimin, ne zaman ve hangi raporu istediğini tutardım. Kişisel veri içeren sonuç satırlarını loglara yazmazdım.

**Şema boyutu.** Ciro, iade ve müşteri sayısı gibi tanımları bir raporlama kataloğunda toplardım. Her soruda, kullanıcının rolüne açık olan görünümler arasından ilgili olanların sütunlarını ve ilişkilerini modele verirdim. Örneğin aylık ciro sorusu için satış görünümleri ve ciro tanımı yeterli olurdu.

**SQL lehçesi.** SQLite’a özgü tarih ve gruplama ifadelerini Oracle’a uygun sorgu örnekleriyle değiştirirdim. Türkiye saatine göre ay ve yıl sınırlarını test ederek aynı iş kuralının Oracle’da da aynı sonucu verdiğini doğrulardım. Kullanıcıdan gelen filtre değerlerini bağlama parametreleriyle iletirdim.

**Maliyet.** Model tarafında gönderilen şema ve sonuç verisini sorunun ihtiyacıyla sınırlardım. Oracle tarafında süre ve satır sınırı koyar, büyük tabloları tarayan raporlarda tarih aralığı isterdim. Sık kullanılan aylık raporları önceden hesaplamayı değerlendirirdim. Hangi adımın yavaşladığını görebilmek için model ve sorgu sürelerini ayrı ölçerdim.
