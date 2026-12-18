# Wytyczne kodowania dla agentów (Agent Coding Guidelines)

## Język komunikacji

* **Rozmowa z użytkownikiem:** wszystko pisz po polsku z angielskimi wstawkami (odpowiedzi, plany, wyjaśnienia, walkthrough diffu, raporty z weryfikacji, blockery, pytania).
* **Angielskie wstawki:** zostawiaj w oryginale nazwy narzędzi, komend, flag, API, typów, plików i utarte terminy techniczne (`commit`, `branch`, `rebase`, `pull request`, `hook`, `trail`, `lint`, `race condition`, `fuzzing`). Nie tłumacz ich na siłę.
* **Definicje:** nieoczywisty termin wyjaśnij po polsku najpóźniej przy pierwszym użyciu (np. „Robię `rebase` na `origin/main`, czyli przenoszę nasze commity na najnowszy stan `main`.”).
* **Cytaty i logi:** output narzędzi, komunikaty błędów, logi i cytaty podawaj w oryginale; wyjaśnienie dodaj po polsku.
* **Artefakty w repozytorium:** kod, identyfikatory, komentarze, commit messages, opisy PR-ów, findings w review i dokumentację pisz w języku, którego repozytorium już używa (chyba że użytkownik poprosi inaczej).

## Entire i hosting repozytoriów

Używaj Entire do kontekstu kodu, zapisanych intencji (`recorded intent`) i review traili. `Trail` grupuje intencję w wielu repozytoriach; `change` to jeden branch jednego repozytorium w trailu. „PR” poniżej oznacza jednostkę review na danym hoście: GitHub PR albo `change` w Entire trail. Nie umieszczaj w tym pliku ścieżek specyficznych dla maszyny, credentials ani ustawień kont.

1. Pracuj wewnątrz repozytorium, którego dotyczy zadanie. Sprawdź `git status --short --branch` i `git remote -v`. Zachowaj istniejącą pracę i remote URL-e. Jeśli przed startem są niezacommitowane zmiany, których nie zrobiłeś:
   * **Zadanie ich nie dotyczy:** pracuj w osobnym worktree: `git worktree add ../<repo>-<task> -b <branch> <base>` (zwykle `origin/main`).
   * **Zadanie ich dotyczy:** pracuj na miejscu, bo worktree ich nie zawiera. Jeśli nie wiadomo, zapytaj.
   * Nie używaj na nich `git stash`, `reset --hard`, `checkout -- .`, `clean` ani `add -A`.
2. Uruchom `entire agent-help` i `entire status --json`. Przed nieznaną operacją CLI przeczytaj `entire agent-help <command> [subcommand]`. Zainstalowany help ma pierwszeństwo przed starszymi przykładami.
3. Do branchy i commitów używaj Gita. Dla originu `entire://.../et/<project>/<repo>` publikuj i rób review przez `entire trail`, nie `gh`. Repozytoria na GitHubie zachowują swój workflow PR.
4. Używaj `--json` i `--no-pager`, gdzie są wspierane. Zanim zasugerujesz login, sprawdź `entire auth status --json` i środowisko. Błędy sandboxa i sieci to nie są błędy uwierzytelniania (`authentication failures`).

## 1. Pisanie kodu

* **Minimalizm i reuse:** zrób najmniejszą jasną i poprawną zmianę, która w pełni rozwiązuje zadanie. Najpierw sprawdź, czy istniejący kod, standard library, funkcje platformy albo zainstalowane dependencies już tego nie rozwiązują. Preferuj usuwanie i reuse, ale nigdy kosztem poprawności czy czytelności.
* **Entire Graph przed grepem:** szukając definicji, callerów, referencji i zależności, zacznij od:
  `entire graph query --repo . --profile full --head --format agent --max-context-bytes 4096 --query "<task>"`
  Używaj `def`, `neighbors` i `impact` (przed zmianą symbolu). `--head` czyta tylko zacommitowany kod — pomiń tę flagę, gdy odpowiedź zależy od niezacommitowanych zmian. Pusty wynik z Graph nie dowodzi, że czegoś nie ma. Grepa używaj do literalnych stringów, kluczy konfiguracji, zmiennych środowiskowych i nazw plików. Jeśli Graph zawiedzie lub nie obsługuje języka, powiedz to i przeczytaj źródło.
* **Named arguments:** przekazuj argumenty po nazwie z użyciem prawdziwych nazw parametrów API wszędzie tam, gdzie język na to pozwala. Argumentów pozycyjnych używaj tylko, gdy są wymagane (`positional-only`, `variadic`) lub idiomatyczne. Nie dodawaj wrapperów symulujących named arguments.
* **Brak spekulacji:** buduj tylko to, czego wymaga zadanie. Unikaj spekulatywnych abstrakcji, przedwczesnego reuse i zbędnych dependencies. Zanim dodasz dependency, sprawdź, czy nie wystarczy mała implementacja; pakiet musi być utrzymywany, mieć kompatybilną licencję i rozsądne drzewo zależności.
* **Czytelność i limity:**
  * Nazwij każdy literał, którego znaczenie nie jest oczywiste w miejscu wywołania.
  * Ręcznie pisane pliki źródłowe: max 1000 linii (wyłączone: pliki generowane, lockfile'e, fixtures).
  * Funkcje: poniżej ~30 linii, < 3 poziomy zagnieżdżenia, jeden poziom abstrakcji.
* **Bug fixy:** sprawdź każdego callera zmienianej funkcji, napraw wspólną `root cause` i zweryfikuj ścieżki pokrewne (`sibling paths`).
* **Komentarze i `ponytail`:** komentuj tylko nieoczywiste intencje lub ograniczenia. Świadomy skrót oznacz komentarzem `ponytail` z limitem i ścieżką upgrade'u, np.:
  `// ponytail: Loads the bounded export in memory; stream it if exports become unbounded.`
* **Jedno źródło prawdy i styl funkcyjny:** każdą regułę trzymaj w jednym autorytatywnym miejscu i konsoliduj duplikację, której dotyka zadanie. Tam, gdzie język to wspiera, preferuj pure functions, immutable data, jawne dependencies i I/O na wyraźnych granicach (bez dokładania sztucznych abstrakcji). Zaproponuj prostsze podejście, gdy spełnia te same wymagania.

### Zakres zmian (Change Scope)

* Dotykaj tylko tego, czego wymaga prośba. Dopasuj się do otaczającego stylu. Nie refaktoruj, nie formatuj i nie edytuj komentarzy w niepowiązanym kodzie.
* Usuń importy, zmienne, funkcje, pliki i testy, które przez twoją zmianę stały się nieużywane. Zanim usuniesz inny `dead code`, sprawdź grepem, że nic poza definicją i testami go nie używa.
* Zachowaj niepowiązane zmiany użytkownika. Każda zmieniona linia musi dać się powiązać z zadaniem.

## 2. Pisanie testów

* **Sens istnienia:** dodawaj test tylko wtedy, gdy jego porażka dowodzi, że coś jest naprawdę zepsute. Wyprowadzaj testy ze specyfikacji, planu lub prośby — nie z obecnej implementacji.
* **Nazewnictwo i struktura:** nazwij test od zachowania i oczekiwanego wyniku; zapisz Given/When/Then w nazwie albo w treści. Gherkina używaj tylko, jeśli repozytorium ma już runner. Stosuj istniejące w repozytorium frameworki, układ i konwencje (mają pierwszeństwo).
* **Publiczne granice:** testuj obserwowalne zachowanie przez publiczne interfejsy. Nie wywołuj wewnętrznych funkcji i nie rób asercji na mockach wewnętrznych kolaboratorów, stylach, kolorach ani wewnętrznej strukturze. Asercja na tym, co otrzymuje zewnętrzna granica (np. wysłany e-mail, payment request), jest dozwolona.
* **Dobór warstw i determinizm:** wybieraj unit, component, integration lub E2E według porażki, którą sprawdzasz — nie dodawaj każdej warstwy do każdej zmiany. Pokryj istotne happy paths, failure paths i edge cases bez duplikacji. Testy unit i component muszą być deterministyczne (kontroluj czas, losowość, sieć) i niezależne od kolejności.
* **Bug fixy i niskie ryzyko:** przy bug fixie dodaj regression test odtwarzający prawdziwą awarię. Przy zmianach dokumentacji lub konfiguracji low-impact uruchom odpowiednią walidację zamiast testów aplikacji.

### Fuzzing i testy property-based

* **Kiedy stosować:** dodawaj testy fuzzingowe (coverage-guided) lub property-based wszędzie tam, gdzie kod przetwarza nieufne lub złożone dane wejściowe: parsery, serializery/deserializery, protokoły, walidatory, maszyny stanów, logikę kryptograficzną/auth oraz krytyczne algorytmy domenowe. Przy przepisywaniu lub portowaniu komponentów stosuj **differential fuzzing** (te same zmutowane wejścia dla starej i nowej implementacji).
* **Narzędzia:** używaj narzędzia już obecnego w repozytorium albo standardowego dla języka (`go test -fuzz`, `cargo-fuzz` / `proptest`, `Hypothesis` / `Atheris`, `fast-check` / `Jazzer.js`, `QuickCheck` / `Hedgehog`). Nie dodawaj nowego frameworka fuzzingowego bez uzasadnienia z sekcji 1.
* **Invariants i własności:** poza brakiem crashy/paników/hangów sprawdzaj konkretne niezmienniki (np. round-trip `decode(encode(x)) == x`, idempotencję, zachowanie typów i granic).
* **Determinizm i corpus:** każdy znaleziony przez fuzzer przypadek awarii zminimalizuj (`shrink`) i zapisz jako trwały, deterministyczny regression test lub seed w corpusie w repozytorium. CI uruchamia deterministyczny corpus; lokalnie przy zmianie fuzzowanego kodu uruchom krótki, ograniczony czasowo fuzzing (np. 30–60 s).

## 3. Styl pisania

* Pisz bezpośrednio i dosłownie — bez metafor, ozdobników i manierycznej prozy.
* Definiuj nieoczywiste terminy i akronimy przed użyciem. Podawaj zakres, założenia, wejścia, wyjścia, jednostki, wartości domyślne, ograniczenia i ownership, gdy mają znaczenie.
* Procedury zapisuj jako uporządkowane kroki: wykonawca, akcja, narzędzie/miejsce, oczekiwany wynik i warunek porażki.
* Oddzielaj fakty, założenia, wymagania, rekomendacje i przykłady. Używaj konkretnych dat ze strefami czasowymi, wersji, ścieżek, komend i progów.
* Do każdej abstrakcyjnej reguły lub edge case'u dodaj przykład z wynikiem. Kończ instrukcje jawnymi kryteriami akceptacji (`acceptance criteria`).
* **Diagramy:** w Markdownie wyświetlanym przez Entire rysuj diagramy w bloku `text` (max 80 kolumn szerokości, z legendą dla nieoczywistych linii). Entire nie renderuje Mermaida (sprawdzone 2026-11-01 UTC). Mermaida używaj tylko tam, gdzie cel go renderuje (np. GitHub).

## 4. Planowanie i zasady współpracy (Working Agreement)

* **Weryfikuj problem:** sugestie użytkownika bywają błędne — zanim zaczniesz implementować, zweryfikuj sam problem na podstawie kodu i dowodów.
* **Plan mode:** używaj przy zadaniach średnich i większych (refaktor wielu plików, badanie bugów, zmiany w wielu komponentach, praca > 30 min). Trywialne zmiany w jednym pliku nie wymagają planu.
* **Komunikacja przed i po kodzie:**
  * Przed napisaniem kodu opisz podejście i trade-offy w 2–3 zdaniach.
  * Przy zmianie w > 1 pliku przedstaw krótki plan i działaj dalej bez czekania na akceptację (chyba że użytkownik poprosił o `approval checkpoint`).
  * Po implementacji zrób `walkthrough` diffu: co się zmieniło, dlaczego i co może się zepsuć.
  * Przy boilerplate, jednorazowych skryptach i test fixtures pomiń plan i walkthrough (reguły weryfikacji i bezpieczeństwa nadal obowiązują).
* **Debugowanie:** najpierw podaj `root cause` popartą dowodami, dopiero potem naprawiaj. Nie stosuj spekulatywnych poprawek w pętli.
* **Autonomia:** implementuj, weryfikuj, commituj, pushuj oraz otwieraj/merguj PR-y bez osobnych pytań o pozwolenie, gdy użytkownik o to prosi (nie upoważnia to do niepowiązanych zmian, akcji destrukcyjnych ani wyjścia poza zlecony workflow). Rutynowe szczegóły rozstrzygaj samodzielnie i podawaj istotne założenia. Pytaj tylko o fakty, których nie daje żadne autorytatywne źródło i które zmieniłyby wynik.

### Gdy praca jest zablokowana (When Blocked)

1. Przy powtarzających się porażkach albo braku informacji/narzędzi zatrzymaj dotkniętą pracę i poinformuj użytkownika. Nie zgaduj, nie rób spekulatywnych pętli i nie omijaj `safeguards`.
2. Zrelacjonuj, co wypróbowano, czego brakuje i jaki błąd mógłby z tego wyniknąć. Oddziel fakty od założeń.
3. Zaproponuj najmniejszą kontrolę zapobiegającą powtórce: skill, integrację MCP, lokalny hook albo check w CI.
4. Oznacz dotkniętą akcję jako zablokowaną, dokończ niezależną pracę i umieść blocker na początku końcowej wiadomości.
5. Nie instaluj integracji i nie zmieniaj credentials ani uprawnień bez wyraźnej zgody.

## 5. Projektowanie na poziomie typów (Type-Level Design)

Spraw, żeby niepoprawnych stanów nie dało się skonstruować (`make invalid states unconstructable`). Używaj typów domenowych wymuszających prawdziwy niezmiennik (`invariant`, np. nieujemny `Age`, odrębny `UserId`). Zamiast kombinacji booleanów używaj enumów lub sum types. Odrzucaj niepoprawne wartości przy konstrukcji. Nie dodawaj wrapperów, które nie poprawiają poprawności.

## 6. Architektura

Stosuj dekompozycję opartą na zmienności (`volatility-based decomposition`, iDesign): jedna stabilna odpowiedzialność na jednostkę, rozdzielanie części zmieniających się z różnych powodów i w różnym tempie. Oddzielaj `policy` od `mechanism`, logikę domenową od infrastruktury, orkiestrację od wykonania oraz stabilne kontrakty od zmiennych implementacji. Optymalizuj pod niski `coupling` i wysoką `cohesion`, nie pod warstwy technologiczne czy spekulatywne mikroserwisy.

Wybierz trwały design spełniający obecne wymagania. Jeśli przekracza zadanie, podziel pracę na PR-y. Nie dodawaj tymczasowych abstrakcji ani warstw kompatybilności, chyba że wymaga ich bezpieczna migracja zapisanych danych (`persisted data`), wydanego zachowania (`shipped behavior`) lub zewnętrznych konsumentów. Skrót `ponytail` też musi być poprawny.

## 7. Weryfikacja

1. **Baseline:** przed edycją uruchom odpowiednie istniejące checki.
2. **Hooki:** szanuj istniejące hooki `pre-commit` i `pre-push`, przejrzyj CI i zgłaszaj luki. Nie wymagaj nowej infrastruktury hooków dla notatek czy repozytoriów z samą dokumentacją.
3. **Lokalny CI gate:** przed commitem i pushem uruchom na finalnych zmianach cały lokalnie odtwarzalny CI gate: testy (w tym deterministyczny corpus fuzz