/* settings.ini's language key (O2nConfig language): its parsing and bad
 * lines, the order the game is told a language in (settings.ini, then
 * game.ini, then the console: o2n_language), the writer's round trip and
 * the settings app's Language row (o2n_language_*). Built on the host with
 * src/common/config.c and settings_model.c (tests/test_language_setting.py). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "o2n/config.h"
#include "o2n/settings_model.h"

static int g_fail;

#define CHECK(c)                                                                                   \
    do {                                                                                           \
        if (!(c)) {                                                                                \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c);                                    \
            g_fail++;                                                                              \
        }                                                                                          \
    } while (0)

static const char *g_dir;

static void write_file(const char *name, const char *text, char *path, size_t pathsz)
{
    snprintf(path, pathsz, "%s/%s", g_dir, name);
    FILE *f = fopen(path, "w");
    if (!f) {
        printf("cannot write %s\n", path);
        exit(2);
    }
    fputs(text, f);
    fclose(f);
}

static char *read_file(const char *path)
{
    FILE *f = fopen(path, "r");
    if (!f) {
        printf("cannot read %s\n", path);
        exit(2);
    }
    static char buf[16384];
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    buf[n] = 0;
    fclose(f);
    return buf;
}

static O2nConfig *load_settings(const char *text)
{
    char path[512];
    write_file("settings.ini", text, path, sizeof(path));
    O2nConfig *cfg = calloc(1, sizeof(*cfg));
    if (!cfg || !o2n_config_load(cfg, path)) {
        printf("o2n_config_load failed\n");
        exit(2);
    }
    return cfg;
}

static O2nGameInfo *load_game(const char *text)
{
    char path[512];
    write_file("game.ini", text, path, sizeof(path));
    O2nGameInfo *gi = calloc(1, sizeof(*gi));
    if (!gi || !o2n_game_info_load(gi, path)) {
        printf("o2n_game_info_load failed\n");
        exit(2);
    }
    return gi;
}

/* cfg saved, as text (in a static buffer of read_file). */
static const char *saved(const O2nConfig *cfg)
{
    char path[512];
    snprintf(path, sizeof(path), "%s/saved.ini", g_dir);
    remove(path); /* a new file: the writer's own order, nothing kept */
    if (!o2n_config_save(cfg, path)) {
        printf("o2n_config_save failed\n");
        exit(2);
    }
    return read_file(path);
}

static void test_parse(void)
{
    O2nConfig *cfg = load_settings("version = 3\nlanguage = fr\n");
    CHECK(strcmp(cfg->language, "fr") == 0 && cfg->ignored_n == 0);
    free(cfg);
    cfg = load_settings("language = zh-Hans\n");
    CHECK(strcmp(cfg->language, "zh-Hans") == 0);
    free(cfg);
    /* No line, and game: none of its own. */
    cfg = load_settings("version = 3\n");
    CHECK(cfg->language[0] == 0 && cfg->ignored_n == 0);
    free(cfg);
    cfg = load_settings("language = pt-BR\nlanguage = game\n");
    CHECK(cfg->language[0] == 0 && !cfg->language_set && cfg->ignored_n == 0);
    free(cfg);
    /* console: the console's language, also over game.ini's. */
    cfg = load_settings("language = pt-BR\nlanguage = console\n");
    CHECK(cfg->language[0] == 0 && cfg->language_set && cfg->ignored_n == 0);
    free(cfg);
    /* Bad values: logged (ignored lines), the line before kept, the boot
       goes on (the loader still succeeds). */
    cfg = load_settings("language = de\n"
                        "language = en_US\n"
                        "language = zh-Hans-X\n"
                        "language = 9x\n"
                        "language =\n");
    CHECK(strcmp(cfg->language, "de") == 0);
    CHECK(cfg->ignored_n == 4);
    CHECK(cfg->ignored[0].line == 2 && cfg->ignored[0].reason == O2N_IGNORED_BASE);
    CHECK(strcmp(cfg->ignored[0].key, "language") == 0);
    CHECK(cfg->ignored[3].line == 5 && cfg->ignored[3].reason == O2N_IGNORED_BASE);
    char t[256];
    o2n_config_ignored_text(cfg, 0, t, sizeof(t));
    CHECK(strcmp(t, "settings.ini line 2: language: not a language code such as en-US (or "
                    "console); ignored") == 0);
    free(cfg);
    /* Not per mode: in a section it is ignored, and the base keeps its own. */
    cfg = load_settings("language = ja\n[handheld]\nlanguage = fr\nfps_limit = 20\n"
                        "[handheld_charging]\nlanguage = de\n");
    CHECK(strcmp(cfg->language, "ja") == 0);
    CHECK(cfg->ignored_n == 2 && cfg->ignored[0].reason == O2N_IGNORED_KEY);
    CHECK(cfg->ignored[0].section == O2N_MODE_HANDHELD && cfg->ignored[0].line == 3);
    CHECK(cfg->ignored[1].section == O2N_MODE_CHARGING);
    o2n_config_ignored_text(cfg, 0, t, sizeof(t));
    CHECK(strstr(t, "[handheld] language is not a per-mode setting") != NULL);
    /* Every profile gets the base's language. */
    O2nConfig *m = calloc(1, sizeof(*m));
    for (uint32_t md = 0; md < O2N_MODE_COUNT; md++) {
        o2n_config_for_mode(cfg, md, m);
        CHECK(strcmp(m->language, "ja") == 0);
    }
    free(m);
    free(cfg);
    /* The same check as game.ini's. */
    CHECK(o2n_language_valid("en-US") && o2n_language_valid("es-419"));
    CHECK(!o2n_language_valid("") && !o2n_language_valid("-en") && !o2n_language_valid("12"));
    CHECK(!o2n_language_valid("zh-Hans1") && !o2n_language_valid("en US"));
}

static void test_precedence(void)
{
    O2nGameInfo *gi = load_game("title_id = 0x0100000000001234\nlanguage = ja\n");
    O2nGameInfo *plain = load_game("title_id = 0x0100000000001234\n");
    CHECK(strcmp(gi->language, "ja") == 0 && gi->language_bad_line == 0);
    O2nConfig *set = load_settings("language = fr\n");
    O2nConfig *none = load_settings("language = game\n");
    const char *from = "x";
    /* settings.ini over game.ini over the console. */
    CHECK(strcmp(o2n_language(gi, set, &from), "fr") == 0);
    CHECK(from && strcmp(from, O2N_SETTINGS_NAME) == 0);
    CHECK(strcmp(o2n_language(gi, none, &from), "ja") == 0);
    CHECK(from && strcmp(from, O2N_GAME_INFO_NAME) == 0);
    CHECK(strcmp(o2n_language(plain, none, &from), "") == 0 && from == NULL);
    CHECK(strcmp(o2n_language(plain, set, &from), "fr") == 0);
    CHECK(from && strcmp(from, O2N_SETTINGS_NAME) == 0);
    /* console in settings.ini: the console's, also over game.ini's. */
    O2nConfig *console = load_settings("language = console\n");
    CHECK(strcmp(o2n_language(gi, console, &from), "") == 0 && from == NULL);
    /* The same answers once game.ini's defaults are in (the boot and the
       settings app call o2n_config_game_defaults first). */
    o2n_config_game_defaults(console, gi);
    CHECK(strcmp(o2n_language(gi, console, &from), "") == 0 && from == NULL);
    o2n_config_game_defaults(none, gi);
    CHECK(strcmp(none->language, "ja") == 0);
    CHECK(strcmp(o2n_language(gi, none, &from), "ja") == 0);
    CHECK(from && strcmp(from, O2N_GAME_INFO_NAME) == 0);
    o2n_config_game_defaults(set, gi);
    CHECK(strcmp(o2n_language(gi, set, &from), "fr") == 0);
    CHECK(from && strcmp(from, O2N_SETTINGS_NAME) == 0);
    free(console);
    /* Either may be missing. */
    CHECK(strcmp(o2n_language(NULL, set, NULL), "fr") == 0);
    CHECK(strcmp(o2n_language(gi, NULL, &from), "ja") == 0);
    CHECK(strcmp(o2n_language(NULL, NULL, &from), "") == 0 && from == NULL);
    /* game.ini's bad line still refuses the boot (language_bad_line). */
    O2nGameInfo *bad = load_game("title_id = 0x0100000000001234\nlanguage = en_US\n");
    CHECK(bad->language_bad_line == 2 && bad->language[0] == 0);
    free(bad);
    free(gi);
    free(plain);
    free(set);
    free(none);
}

/* settings.ini with a language and two sections. */
static const char k_written[] =
    "version = 3\n"
    "console_mode = handheld\n"
    "language = pt-BR\n"
    "fps_limit = 30\n"
    "option = fog:off on\n"
    "\n"
    "[docked]\n"
    "fps_limit = 60\n"
    "\n"
    "[handheld]\n"
    "render = 960x540\n";

static void test_round_trip(void)
{
    O2nConfig *cfg = load_settings(k_written);
    CHECK(strcmp(cfg->language, "pt-BR") == 0 && cfg->ignored_n == 0);
    /* Written, read back and written again: byte for byte the same, the
       sections last. */
    char once[16384];
    snprintf(once, sizeof(once), "%s", saved(cfg));
    CHECK(strstr(once, "\nlanguage = pt-BR\n") != NULL);
    CHECK(strstr(once, "\n\n[docked]\nfps_limit = 60\n\n[handheld]\nrender = 960x540\n") != NULL);
    O2nConfig *again = load_settings(once);
    CHECK(again->ignored_n == 0 && strcmp(saved(again), once) == 0);
    free(again);
    free(cfg);
    /* A hand-written file: the writer's order, the language after
       console_mode, then the same bytes on each save. */
    cfg = load_settings("[docked]\nfps_limit = 60\n");
    free(cfg);
    cfg = load_settings("language = zh-Hant\nconsole_mode = auto\n# note\n");
    char first[16384];
    snprintf(first, sizeof(first), "%s", saved(cfg));
    const char *cm = strstr(first, "\nconsole_mode = auto\n");
    const char *ln = strstr(first, "\nlanguage = zh-Hant\n");
    CHECK(cm && ln);
    O2nConfig *back = load_settings(first);
    CHECK(strcmp(back->language, "zh-Hant") == 0);
    CHECK(strcmp(saved(back), first) == 0);
    free(back);
    free(cfg);
    /* Without a language of its own: no line (game.ini and the console
       decide), and none after a round trip. */
    cfg = load_settings("language = game\n");
    snprintf(first, sizeof(first), "%s", saved(cfg));
    CHECK(strstr(first, "language") == NULL);
    back = load_settings(first);
    CHECK(back->language[0] == 0 && strcmp(saved(back), first) == 0);
    free(back);
    free(cfg);
    /* A bad line is not kept. */
    cfg = load_settings("language = en_US\n");
    CHECK(strstr(saved(cfg), "language") == NULL);
    free(cfg);
    /* A per-mode section store leaves the language alone. */
    O2nGameInfo *gi = load_game("title_id = 0x0100000000001234\nlanguage = ja\n");
    cfg = load_settings("language = ko\n");
    O2nConfig *view = calloc(1, sizeof(*view));
    o2n_mode_view(gi, cfg, O2N_MODE_DOCKED, view);
    CHECK(strcmp(view->language, "ko") == 0);
    view->fps_limit = 60;
    CHECK(o2n_mode_view_store(gi, cfg, O2N_MODE_DOCKED, view));
    CHECK(strcmp(cfg->language, "ko") == 0);
    const char *s = saved(cfg);
    const char *lang = strstr(s, "\nlanguage = ko\n"), *docked = strstr(s, "\n[docked]\n");
    CHECK(lang && docked && lang < docked && strstr(docked, "language") == NULL);
    free(view);
    free(cfg);
    free(gi);
}

static void test_model(void)
{
    O2nConfig *cfg = load_settings("version = 3\n");
    CHECK(o2n_language_choices(cfg) == 1 + O2N_LANGUAGE_COUNT);
    CHECK(o2n_language_choice(cfg) == 0);
    char t[256];
    o2n_language_value(cfg, "en-US", 0, t, sizeof(t));
    CHECK(strcmp(t, "Console: American English (en-US)") == 0);
    o2n_language_value(cfg, "", 0, t, sizeof(t));
    CHECK(strcmp(t, "Console") == 0);
    for (uint32_t i = 0; i < O2N_LANGUAGE_COUNT; i++) {
        const char *c = o2n_languages[i].code;
        /* Each one passes the check settings.ini and game.ini make, and
           fits the field. */
        CHECK(o2n_language_valid(c) && strlen(c) < sizeof(cfg->language));
        o2n_language_set(cfg, i + 1);
        CHECK(strcmp(cfg->language, c) == 0 && o2n_language_choice(cfg) == i + 1);
        CHECK(o2n_language_choices(cfg) == 1 + O2N_LANGUAGE_COUNT);
        /* Saved and read back, the same choice. */
        char path[512];
        snprintf(path, sizeof(path), "%s/model.ini", g_dir);
        CHECK(o2n_config_save(cfg, path));
        O2nConfig *back = calloc(1, sizeof(*back));
        CHECK(o2n_config_load(back, path) && o2n_language_choice(back) == i + 1);
        free(back);
    }
    /* The console's: language = console in the file, and back. */
    o2n_language_set(cfg, 0);
    CHECK(cfg->language[0] == 0 && cfg->language_set && o2n_language_choice(cfg) == 0);
    CHECK(strstr(saved(cfg), "\nlanguage = console\n") != NULL);
    free(cfg);

    /* A code set by hand outside the list: one more choice, kept until
       another is picked. */
    cfg = load_settings("language = en\n");
    CHECK(o2n_language_choices(cfg) == 2 + O2N_LANGUAGE_COUNT);
    CHECK(o2n_language_choice(cfg) == 1 + O2N_LANGUAGE_COUNT);
    o2n_language_value(cfg, "en-US", 1 + O2N_LANGUAGE_COUNT, t, sizeof(t));
    CHECK(strcmp(t, "en") == 0);
    o2n_language_set(cfg, 1 + O2N_LANGUAGE_COUNT);
    CHECK(strcmp(cfg->language, "en") == 0);
    o2n_language_set(cfg, 3);
    CHECK(strcmp(cfg->language, "fr") == 0 && o2n_language_choices(cfg) == 1 + O2N_LANGUAGE_COUNT);
    free(cfg);
}

int main(int argc, char **argv)
{
    g_dir = argc > 1 ? argv[1] : ".";
    test_parse();
    test_precedence();
    test_round_trip();
    test_model();
    if (g_fail) {
        printf("%d check(s) failed\n", g_fail);
        return 1;
    }
    printf("language setting passed\n");
    return 0;
}
