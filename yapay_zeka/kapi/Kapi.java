import app.kadro.analysis.AiReading;
import app.kadro.analysis.Condition;
import app.kadro.analysis.Eligibility;
import app.kadro.analysis.EligibilityAnalyzer;
import app.kadro.analysis.RequirementExtractor;
import app.kadro.data.AnalysisState;
import app.kadro.data.Listing;
import app.kadro.data.ListingKind;
import app.kadro.data.Profile;
import app.kadro.data.Requirements;
import kotlin.Unit;
import kotlinx.serialization.json.Json;
import kotlinx.serialization.json.JsonArray;
import kotlinx.serialization.json.JsonElement;
import kotlinx.serialization.json.JsonElementKt;
import kotlinx.serialization.json.JsonKt;
import kotlinx.serialization.json.JsonObject;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Kapı (2026-12-19): okuma dosyalarını telefonun motoruna (denetim.jar'ın içindeki AiReading.alone + EligibilityAnalyzer)
 * dışarıdan verilen adaylarla sorar ve her (dosya, aday) için kararı ve şartlarını yazar. Motoru DEĞİŞTİRMEZ, yalnızca
 * çağırır; Claude'a hiçbir şey göndermez. Karar vermez: hangi sonucun şüpheli olduğuna yapay_zeka/kapi.py bakar.
 *
 * Derleme (kapi.py kendisi yapar):  javac -cp denetim.jar -d <klasör> Kapi.java
 * Kullanım:  java -cp denetim.jar:<klasör> Kapi --adaylar adaylar.json [--bugun YYYY-AA-GG] okuma1.json okuma2.json …
 *   adaylar.json: [{"ad": "yalın LISANS ERKEK", "profil": { … Profile'ın JSON hali … }}, …]
 * Çıktı (stdout, UTF-8): [{"file": "...", "motor": 60, "skipped": "neden"} | {"file": "...", "motor": 60, "adaylar": {"<ad>":
 *   {"tier", "percent", "conds": [{"key", "check", "title", "summary", "penalty"}]}}}]; "motor" motorun sürümüdür
 *   (RequirementExtractor.VERSION). Çıkış kodu: 0; kullanım hatasında 2.
 */
public final class Kapi {
    private static String q(String s) {
        if (s == null) return "null";
        StringBuilder b = new StringBuilder("\"");
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"': b.append("\\\""); break;
                case '\\': b.append("\\\\"); break;
                case '\n': b.append("\\n"); break;
                case '\r': b.append("\\r"); break;
                case '\t': b.append("\\t"); break;
                default:
                    if (c < 0x20) b.append(String.format("\\u%04x", (int) c)); else b.append(c);
            }
        }
        return b.append('"').toString();
    }

    private static String verdict(Eligibility e) {
        StringBuilder b = new StringBuilder("{\"tier\": ").append(q(e.getTier().name())).append(", \"percent\": ").append(e.getPercent()).append(", \"conds\": [");
        boolean first = true;
        for (Condition c : e.getConditions()) {
            if (!first) b.append(", ");
            first = false;
            b.append("{\"key\": ").append(q(c.getKey().name())).append(", \"check\": ").append(q(c.getCheck().name()))
             .append(", \"title\": ").append(q(c.getTitle())).append(", \"summary\": ").append(q(c.getSummary()))
             .append(", \"penalty\": ").append(c.getPenalty()).append('}');
        }
        return b.append("]}").toString();
    }

    public static void main(String[] a) throws Exception {
        LocalDate day = LocalDate.now(ZoneId.of("Europe/Istanbul"));
        String candidates = null;
        List<String> files = new ArrayList<>();
        for (int i = 0; i < a.length; i++) {
            if (a[i].equals("--bugun") && i + 1 < a.length) day = LocalDate.parse(a[++i]);
            else if (a[i].equals("--adaylar") && i + 1 < a.length) candidates = a[++i];
            else files.add(a[i]);
        }
        if (candidates == null || files.isEmpty()) {
            System.err.println("Kullanım: java -cp denetim.jar:<klasör> Kapi --adaylar adaylar.json [--bugun YYYY-AA-GG] okuma.json …");
            System.exit(2);
        }
        Json json = JsonKt.Json(Json.Default, b -> { b.setIgnoreUnknownKeys(true); b.setLenient(true); return Unit.INSTANCE; });
        Map<String, Profile> who = new LinkedHashMap<>();
        JsonArray list = JsonElementKt.getJsonArray(json.parseToJsonElement(Files.readString(new File(candidates).toPath(), StandardCharsets.UTF_8)));
        for (JsonElement el : list) {
            JsonObject o = JsonElementKt.getJsonObject(el);
            who.put(JsonElementKt.getJsonPrimitive(o.get("ad")).getContent(), json.decodeFromString(Profile.Companion.serializer(), o.get("profil").toString()));
        }
        kotlinx.datetime.LocalDate today = new kotlinx.datetime.LocalDate(day);
        long epoch = day.toEpochDay();
        int motor = -1;  // motorun sürümü (RequirementExtractor.VERSION): çalışırken okunur, derlemede gömülmesin
        try { motor = RequirementExtractor.class.getField("VERSION").getInt(null); } catch (Throwable t) { /* bilinmiyor */ }
        StringBuilder out = new StringBuilder("[");
        boolean firstFile = true;
        for (String path : files) {
            if (!firstFile) out.append(",\n");
            firstFile = false;
            out.append("{\"file\": ").append(q(path)).append(", \"motor\": ").append(motor);
            try {
                AiReading.File ai = AiReading.INSTANCE.parse(Files.readString(new File(path).toPath(), StandardCharsets.UTF_8));
                Requirements req = ai == null || ai.getResult().getAcademic() ? null : AiReading.INSTANCE.alone(ai, ai.getInstitution(), ai.getTitle());
                if (req == null) {
                    out.append(", \"skipped\": ").append(q(ai == null ? "okuma dosyası çözülemedi" : ai.getResult().getAcademic() ? "akademik ilan" : "okumada kadro yok")).append('}');
                    continue;
                }
                // Telefonun ilk gördüğü hal: yalnızca bu okuma. Süresi bitmiş ilan "Kapandı" çıkıp satırı gizlemesin.
                Listing l = new Listing(ai.getId(), ai.getInstitution(), ai.getTitle(), null, epoch, epoch, epoch + 10, "",
                        RequirementExtractor.INSTANCE.guessCategory(ai.getInstitution(), ai.getTitle()), null,
                        RequirementExtractor.INSTANCE.positionsFromTitle(ai.getTitle()), ListingKind.NORMAL, null, null, AnalysisState.DONE, 0L,
                        true, false, false, false, null);
                out.append(", \"adaylar\": {");
                boolean first = true;
                for (Map.Entry<String, Profile> c : who.entrySet()) {
                    Eligibility e = EligibilityAnalyzer.INSTANCE.analyze(c.getValue(), l, req, today);
                    if (!e.getAlternatives().isEmpty()) e = e.getAlternatives().get(0);
                    if (!first) out.append(", ");
                    first = false;
                    out.append(q(c.getKey())).append(": ").append(verdict(e));
                }
                out.append("}}");
            } catch (Throwable t) {  // bir dosyanın hatası ötekileri durdurmaz
                String m = t.getClass().getSimpleName() + ": " + (t.getMessage() == null ? "" : t.getMessage());
                out.append(", \"skipped\": ").append(q("denetlenemedi: " + (m.length() > 200 ? m.substring(0, 200) : m))).append('}');
            }
        }
        out.append("]\n");
        System.out.write(out.toString().getBytes(StandardCharsets.UTF_8));
        System.out.flush();
    }
}
