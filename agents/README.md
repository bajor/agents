# Współdzielone instrukcje dla agentów (shared agent instructions)

Trzymaj jeden globalny plik instrukcji w `~/AGENTS.md`, w katalogu domowym (home
directory), a nie w katalogu głównym systemu plików (filesystem root). Użyj
[AGENTS.md](AGENTS.md) jako template'u. Utrzymywany template znajduje się teraz
w `bajor/skills/agents/AGENTS.md`, przeniesiony z
`bajor/tools-configs/agents/AGENTS.md`.

Template jest napisany po polsku, z angielskimi wstawkami, i każe agentom w ten
sam sposób rozmawiać z użytkownikiem.

Migrujesz z checkoutu tools-configs? Zanim zaktualizujesz ten checkout, przepnij
wszystkie linki na samodzielny `~/AGENTS.md`; jego katalog `agents/` został
usunięty.

1. Utwórz lub zaktualizuj `~/AGENTS.md`, łącząc template z istniejącymi regułami
   z tego pliku i z plików instrukcji harnessów poniżej. Zanim zastąpisz
   istniejące pliki, zrób ich backup.
2. Zrób backup istniejących plików instrukcji harnessów, a potem zastąp je
   bezpośrednimi symlinkami do `~/AGENTS.md`:

   | Harness | Globalny plik instrukcji |
   | --- | --- |
   | Claude Code | `~/.claude/CLAUDE.md` |
   | OpenAI Codex | `~/.codex/AGENTS.md` |
   | OpenCode | `~/.config/opencode/AGENTS.md` |

   To są ścieżki domyślne; jeśli katalogi są nadpisane w konfiguracji, użyj
   skonfigurowanych.
3. Uruchom nowe sesje Claude Code i Codex. OpenCode automatycznie przeładowuje
   globalne instrukcje przed kolejnym requestem do modelu.

Nie linkuj globalnych instrukcji do checkoutu Gita: przełączenie brancha nie
może zmieniać twoich globalnych reguł. Aktualizuj `~/AGENTS.md` świadomie, gdy
przyjmujesz zmiany z tego template'u. Ten katalog to template instrukcji, a nie
instalowalny skill; `npx skills add bajor/skills` nie instaluje tych globalnych
instrukcji.

Setup jest zakończony, gdy wszystkie trzy symlinki wskazują bezpośrednio na
`~/AGENTS.md` i narzędzia ładują te same reguły.
