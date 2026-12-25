---
name: ipad-review-export
description: Używaj, gdy użytkownik chce dostać change summary, plan, review albo opis architektury jako czysty PDF do druku, który przeczyta i oznaczy Apple Pencilem na iPadzie. Triggery to m.in. „wyślij to na iPada”, „zrób PDF do review”, „wyeksportuj plan do oznaczenia”, "send this to my iPad", "make a review PDF", "export the plan for markup", "PDF I can write on" albo każda prośba o przekazanie pracy do czytania na tablecie. PDF jest po polsku z angielskimi wstawkami. Pojęcia o strukturze są rysowane jako inline SVG figures. Ma dwa rejestry, czyli change summary na 2 do 6 stron oraz deep dive, który dla każdej decyzji zapisuje constraints, trade-offy i headroom limitów na tylu stronach, ile potrzeba. W parze z ipad-review-import, który wczytuje oznaczony PDF z powrotem.
---

# ipad-review-export

Zamień bieżący wynik pracy (diff, plan, sekcję architektury) w złożony PDF A4,
a potem umieść go w folderze iCloud Drive, który widać w aplikacji Files na
iPadzie. Użytkownik oznacza go na miejscu Pencilem; towarzyszący skill
`ipad-review-import` wczytuje te adnotacje z powrotem i je stosuje.

Zakres (scope): macOS z zainstalowanym Google Chrome (albo dowolnym Chromium)
i włączonym iCloud Drive. Wynik to jeden PDF na uruchomienie. Poza własną
synchronizacją iCloud dostęp do sieci nie jest potrzebny.

## Stałe (Constants)

```bash
INBOX="$HOME/Library/Mobile Documents/com~apple~CloudDocs/iPad Review"
ARCHIVE="$HOME/.cache/ipad-review/sent"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# Jeśli brakuje Chrome, użyj dowolnej binarki Chromium: /Applications/Chromium.app/...
# albo `command -v chromium chrome google-chrome` z PATH.
SCRATCH="$(mktemp -d)"                 # tu trafiają wszystkie pliki tymczasowe
NAME="$(date +%Y-%m-%d-%H%M)-<slug>"   # <slug>: krótki temat w kebab-case
```

## Workflow

1. **Zbierz treść.** Wykonawca (actor): agent. Zbierz to, co użytkownik chce
   przejrzeć: `git diff`/`git log` dla zmian, plik planu dla planów, wskazane
   dokumenty dla architektury. Oczekiwany wynik: da się jednym zdaniem
   powiedzieć, jaki zestaw decyzji (decision set) czytelnik przegląda.
   Porażka: prośba nie wskazuje żadnego artefaktu do review; zapytaj, o który
   chodzi.

2. **Napisz dokument jako HTML.** Wykonawca: agent, Write tool. Skopiuj
   `assets/template.html` (ścieżka względem tego skilla) do
   `$SCRATCH/review.html` i zastąp wszystko wewnątrz `<main>` poza headerem,
   końcowymi pytaniami o formę odpowiedzi i końcową legendą. Nie ruszaj CSS.
   Dokument to narzędzie do review, a nie
   zrzut treści. Jego kształt:
   - Język: polski z angielskimi wstawkami, pisany prostym, zrozumiałym
     językiem bez zbędnego żargonu (w duchu skilla `/bro`). Terminy techniczne
     oraz nazwy plików, komend, flag, API i typów zostają po angielsku. Kodu
     i cytatów z kodu nie tłumacz.
   - Tytuł nazywa zestaw decyzji, a nie nazwę brancha.
   - Linia meta: data, repozytorium i branch, krótki SHA commita, autor.
   - Rozpisz kolejność konceptów przed redakcją. W podsumowaniu użyj najwyżej
     sześciu zdań o tym, co się zmieniło i dlaczego. Potem przedstaw po jednym
     koncepcie na sekcję z numerowanym nagłówkiem, np. „1. Zapis wersji”
     i „2. Odzyskiwanie po błędzie”. Wyjaśnij każdy koncept w krótkich
     akapitach, po jednej myśli na akapit. Umieść kod, tabelę lub diagram obok
     wyjaśnienia, którego dotyczy.
   - Każdy akapit (także w podsumowaniu) oraz każdy samodzielny blok kodu,
     tabelę i diagram umieść w osobnym `<div class="review-block">`.
     Template dodaje pod blokiem puste miejsce na kilka linii pisma. Zostaw
     je także po ostatnim bloku każdego konceptu. Przy podziale strony
     trzymaj blok razem z jego miejscem na notatki. Jeśli blok jest za długi,
     podziel jego treść na krótsze bloki.
   - Głębia: każda decyzja zapisuje prozą i w tej kolejności: (a) constraint,
     który ją wymusza: regułę platformy, zmierzoną liczbę albo wymaganie
     właściciela, nazwane razem z liczbą; (b) trade-off: z czego wybór
     rezygnuje oraz najmocniejszą odrzuconą alternatywę z powodem, dla którego
     przegrała; (c) jeśli istnieje limit (cap) lub budżet: limit, zmierzoną
     wartość względem niego, pozostały headroom i zachowanie po osiągnięciu
     limitu. Punkt bez żadnego z tych elementów to kontekst, a nie decyzja;
     włącz go do podsumowania albo usuń.
   - Rejestr i długość: nie ma limitu stron. Change summary jest tak krótkie,
     jak pozwalają jego decyzje; gdy użytkownik prosi o głębię (deep dive,
     „za płytko”, "not deep enough", studium architektury), weź tyle stron,
     ile potrzebują constraints i trade-offy. Głębia nigdy nie bierze się
     z powtarzania tego samego dłużej; bierze się z constraints, odrzuconych
     alternatyw, liczb i ich konsekwencji.
   - Diagramy: każde pojęcie o strukturze (flow, topologia, lifecycle,
     warstwy) jest rysowane jako inline SVG figure zgodnie z regułami
     z sekcji Diagramy poniżej. Żaden diagram w ASCII-art nie trafia do
     PDF-a. W deep dive limit, na który działa zmierzona presja, zasługuje na
     figure z paskiem budżetu (budget bar), który pokazuje zużycie względem
     tego, co zostało.
   - Umieść decyzję czekającą na czytelnika w sekcji, której dotyczy. Zacznij
     akapit od pogrubionego „Otwarte, twoja decyzja:”. Puste miejsce pod tym
     akapitem służy na odpowiedź.
   - Na końcu notatek, tuż przed legendą, zachowaj z `assets/template.html`
     osobny `<div class="review-block">` z dwoma polami do zaznaczenia:
     (1) „**Otwarte, twoja decyzja:** Czy odpowiedzieć na zadane pytania lub
     notatki kolejną notatką przy użyciu skilla `ipad-review-export`? ☐ Tak
     ☐ Nie” oraz (2) „☐ Jeśli coś jest jeszcze niejasne lub niespójne,
     odpowiedz kolejną notatką przy użyciu skilla `ipad-review-export`.”.
   Oczekiwany wynik: poprawny plik HTML. Porażka: nie przewiduje się żadnej.

3. **Przepisz prozę w stylu skilla `/bro` i sprawdź poprawność polszczyzny.**
   Wykonawca: agent. Przed wydrukiem PDF-a przejdź przez cały plik
   `$SCRATCH/review.html` w dwóch przebiegach redakcyjnych:
   - **Przebieg zrozumiałości (`/bro`):** użyj skilla `/bro` do uproszczenia
     prozy i tłumaczenia trudniejszych fragmentów tak, żeby były naturalne
     i od razu zrozumiałe. Ponieważ `bro/SKILL.md` ma
     `disable-model-invocation: true`, nie polegaj na automatycznym wywołaniu
     narzędzia — przeczytaj lokalny `bro/SKILL.md` (np. sąsiedni katalog
     `../bro/SKILL.md` albo katalog skilli harnessu), a jeśli nie ma go pod
     ręką, zastosuj jego regułę bezpośrednio: przepisz prozę prościej,
     zwięźlej i bez zbędnego żargonu, jak człowiek do człowieka. Nie usuwaj
     przy tym faktów, liczb, constraints, odrzuconych alternatyw,
     angielskich identyfikatorów (nazw plików, komend, flag, API, typów),
     bloków kodu, diagramów SVG, stałych checkboxów ani końcowej legendy.
   - **Przebieg poprawności polszczyzny:** przeczytaj od początku do końca
     cały tekst polski w `$SCRATCH/review.html` (tytuł, nagłówki,
     podsumowanie, akapity, tabele oraz etykiety i podpisy `<figcaption>`
     w SVG) i popraw każdy błąd językowy:
     - ortografię, interpunkcję, literówki i brakujące polskie znaki
       diakrytyczne (`ą, ć, ę, ł, ń, ó, ś, ź, ż`);
     - gramatykę i odmianę (zgoda rodzaju, liczby i przypadka, także przy
       polskich przyimkach i wstawkach angielskich);
     - składnię oraz kalki z angielskiego — zamień nienaturalne, dosłowne
       tłumaczenia na poprawne, naturalne polskie zdania bez utraty precyzji
       technicznej.
   Oczekiwany wynik: cały tekst w `$SCRATCH/review.html` jest prosty
   w odbiorze i napisany poprawną polszczyzną, przy zachowaniu pełnej
   wartości merytorycznej i nietłumaczonego kodu.
   Porażka: jeśli po przebiegu zostają żargonowe fragmenty, kalki albo błędy
   językowe, popraw `$SCRATCH/review.html` i powtórz ten krok przed drukiem
   PDF-a.

4. **Wydrukuj PDF headless Chrome'em.** Wykonawca: agent, Bash:

   ```bash
   "$CHROME" --headless --disable-gpu --no-first-run \
     --no-default-browser-check --user-data-dir="$SCRATCH/chrome-profile" \
     --no-pdf-header-footer --print-to-pdf="$SCRATCH/$NAME.pdf" \
     "file://$SCRATCH/review.html"
   ```

   `--user-data-dir` musi wskazywać na jednorazowy katalog, inaczej Chrome nie
   wystartuje, gdy Chrome użytkownika jest otwarty. Oczekiwany wynik: Chrome
   loguje "bytes written".
   Porażka: "Failed to create socket directory" albo "Operation not permitted"
   oznacza, że sandbox systemu blokuje sockety Chrome'a; uruchom ponownie tę
   jedną komendę poza sandboxem przez permission gate harnessu.

5. **Sprawdź layout na każdej stronie.** Wykonawca: agent. Jeśli harness czyta
   PDF-y natywnie, przeczytaj bezpośrednio plik `$SCRATCH/$NAME.pdf`, wszystkie strony.
   W przeciwnym razie:

   ```bash
   qlmanage -t -s 1400 -o "$SCRATCH" "$SCRATCH/$NAME.pdf"   # tylko strona 1
   ```

   a potem, jeśli venv skilla `ipad-review-import` istnieje w
   `$HOME/.cache/ipad-review/venv`, wyrenderuj pozostałe strony przez
   `scripts/pdf_pages.py render` z tamtego skilla i też je przeczytaj.
   Oczekiwany wynik: na każdej sprawdzonej stronie nie ma uciętego tekstu ani
   osieroconego nagłówka na dole strony, bloki kodu są całe, a każda SVG figure
   jest kompletna: żadna etykieta nie jest ucięta na krawędzi viewBox, groty
   strzałek są na miejscu, a podpis jest na tej samej stronie co jego figure.
   Sprawdź też, czy po każdym bloku treści zostało puste miejsce na notatki
   na tej samej stronie, w tym po ostatnim bloku przed podziałem strony.
   Strona, której nic nie zdołało wyrenderować, zostaje niesprawdzona; wymień
   ją w końcowej wiadomości. Porażka: popraw HTML i powtórz kroki 4 i 5 jeden
   raz.

6. **Zarchiwizuj czystą kopię.** Wykonawca: agent, Bash:
   `mkdir -p "$ARCHIVE" && cp "$SCRATCH/$NAME.pdf" "$ARCHIVE/"`.
   `ipad-review-import` porównuje (diff) oznaczony plik z tą kopią, żeby
   znaleźć oznaczone strony. Porażka: nie przewiduje się żadnej.

7. **Wyeksportuj na iPada.** Wykonawca: agent, Bash. Najpierw gate:
   `[ -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs" ]`; jeśli tego
   katalogu brakuje, iCloud Drive jest wyłączony na tym Macu: zatrzymaj się
   i powiedz o tym użytkownikowi (`mkdir -p` przed tym checkiem stworzyłby
   lokalny, niesynchronizowany folder i zamaskował porażkę). Dopiero wtedy
   `mkdir -p "$INBOX" && cp "$SCRATCH/$NAME.pdf" "$INBOX/"`.
   iCloud sam wysyła plik; `ls -la "$INBOX"` potwierdzające kopię to jedyny
   potrzebny check. Nie uruchamiaj `brctl status`; streamuje output i zawiesza
   nieinteraktywny shell. Porażka: "Operation not permitted" oznacza, że
   sandbox systemu blokuje zapisy pod `~/Library/Mobile Documents`; uruchom
   ponownie tę jedną komendę poza sandboxem przez permission gate harnessu.

8. **Powiedz użytkownikowi, gdzie jest plik.** Końcowa wiadomość podaje nazwę
   pliku, informację, że pojawi się na iPadzie w Files > iCloud Drive > iPad
   Review, oraz instrukcję adnotacji, przy której round trip działa: otwórz
   PDF, stuknij ołówek Markup, pisz bezpośrednio na stronie, stuknij Done.
   Markup zapisuje do tego samego pliku, a iCloud synchronizuje go z powrotem;
   na iPadzie nie trzeba nic eksportować.

## Diagramy

Pojęcie o strukturze dostaje rysunek (figure): data flows, topologie procesów,
granice zaufania (trust boundaries), lifecycles, warstwy gate'ów. Rysuj go jako
inline SVG; linie wektorowe zostają ostre przy każdym zoomie Pencila, a tusz
z Markup czysto kładzie się na wierzchu. Diagram nadal musi zasłużyć na swoje
miejsce: jeśli wystarczą dwa zwykłe zdania, zostaw zdania.

- Inline `<svg>` wewnątrz `<figure class="diagram">`, a po nim `<figcaption>`,
  który nazywa, co czytelnik ma zobaczyć. Template ostylowuje oba;
  `assets/template.html` zawiera minimalny przykładowy figure.
- Daj każdemu `<svg>` `viewBox` o szerokości około 700 jednostek
  i `width="100%"`. W tej skali 12-jednostkowa etykieta drukuje się jako
  około 8 pt, co jest dolną granicą czytelności; nigdy nie rysuj mniejszego
  tekstu. Trzymaj każdy element wewnątrz viewBox: Chrome ucina na jego
  krawędzi bez ostrzeżenia.
- Używaj tylko klas SVG z template'u (`box`, `wash`, `edge`, `dashed`,
  `boxlabel`, `edgelabel`), żeby figures dziedziczyły kolory (inks) dokumentu.
  Nie dodawaj własnych kolorów i nigdy nie pozwól, żeby sam kolor niósł
  znaczenie: strona może zostać wydrukowana albo przeczytana w skali szarości.
- Groty strzałek pochodzą z `<marker>` zdefiniowanego we własnym `<defs>`
  danego figure, z id unikalnym w całym dokumencie (`arrow-f1`, `arrow-f2`,
  ...). Zduplikowane id markerów w różnych inline SVG wskazują wszystkie na
  pierwszy z nich i psują kolejne figures.
- Gdy style linii różnią się znaczeniem (np. ciągła linia IPC kontra
  przerywany transfer wymagający zgody), dodaj mały wiersz legendy wewnątrz
  SVG, tekstem `edgelabel`.
- Budżet: figure ma najwyżej pół strony wysokości; `break-inside: avoid-page`
  z template'u trzyma go na jednej stronie, więc za wysoki figure wymusza
  podział strony i marnuje papier. Zamiast tego podziel za wysoki diagram na
  dwa figures.

## Kontrakt adnotacji (annotation contract)

Legenda na dole `assets/template.html` to jedyne autorytatywne sformułowanie
kontraktu oznaczeń. Zachowaj ją w każdym eksporcie bez zmian:
`ipad-review-import` odczytuje kontrakt z ostatniej strony samego dokumentu.

## Kryteria akceptacji (acceptance criteria)

- PDF istnieje w `$INBOX` i w `$ARCHIVE` pod tą samą nazwą, o długości, jakiej
  wymaga jego rejestr: krótki dla change summary, wyczerpujący dla zamówionego
  deep dive, w żadnym z nich bez sztucznego wypełniania.
- Treść PDF-a przeszła przebieg zrozumiałości w stylu skilla `/bro`
  (prosty, ludzki język bez zbędnego żargonu, bez utraty faktów, liczb
  i constraints) oraz check poprawności polszczyzny z kroku 3 (poprawna
  ortografia, interpunkcja, gramatyka, znaki diakrytyczne, brak literówek
  i kalek z angielskiego); kod pozostaje nietłumaczony.
- Każdy koncept ma osobną numerowaną sekcję. Pod każdym akapitem i blokiem
  treści jest miejsce na odręczną notatkę na tej samej stronie.
- Każda decyzja nazywa swój wymuszający constraint i swój
  trade-off, a każdy limit, którego dotyczy, pojawia się ze zmierzoną
  wartością, headroomem i zachowaniem po osiągnięciu limitu.
- Decyzje czekające na czytelnika są oznaczone na miejscu leadem
  „Otwarte, twoja decyzja:”; dokument nie ma zbiorczej sekcji pytań
  merytorycznych, a na końcu notatek (tuż przed legendą) zawiera stały blok
  z checkboxami pytający, czy odpowiedzieć na zadane pytania lub notatki
  kolejną notatką przy użyciu skilla `ipad-review-export` oraz czy w razie
  niejasności lub niespójności odpowiedzieć kolejną notatką tym skillem.
- Każde pojęcie o strukturze to inline SVG figure zgodny z regułami z sekcji
  Diagramy; w PDF-ie nie ma diagramu w ASCII-art.
- Check layoutu z kroku 5 został wykonany, łącznie z checkami SVG; strony,
  których nie dało się wyrenderować, są wymienione w końcowej wiadomości.
- Końcowa wiadomość nazywa plik i podaje kroki adnotacji na iPadzie.
