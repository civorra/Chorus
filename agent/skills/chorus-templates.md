# Templates — Chorus Infrastructure Perl

> Loaded by `chorus-check` on the **full path only** (infrastructure absent or incomplete).
> **Do not load on the fast path** (infrastructure already present).
>
> Each section maps to a `chorus-check` phase:
> **T1** → Phase 2 (`Feed.pm`) · **T2** → Phase 3 (`Agent/<Nom>.pm`) · **T3** → Phase 3 (termination `addrule`)
> **T4** → Phase 4 (`Expert.pm`) · **T5** → Phase 5 (`run.pl`)

> ⛔ **Template version tracking — `.template-hash` (see `chorus-check.md` Phase 5.5)**
> The SHA-256 fingerprint of this file is written to `$SANDBOX/agent/.template-hash`
> whenever `chorus-check` regenerates infrastructure. This is **distinct** from
> `.kb-hash` (which tracks KB org content AND YAML rule content — see below):
> `.template-hash` going stale signals that a template was updated since the sandbox
> was last generated — the sandbox infrastructure may embed an obsolete or buggy
> template regardless of KB state.

> **`.kb-hash` format (ENG-041 — extended):** `chorus-check` Phase 5.5 writes two sections
> into `agent/.kb-hash` separated by a `# rules` marker:
> ```
> <sha256>  agent-protection-scope.org       ← bare filename, path-independent
> <sha256>  agent-permitted-use.org
> ...
> # rules
> <sha256>  rules/agent-protection-scope/R01-object-type-assignment.yml
> <sha256>  rules/agent-protection-scope/R02-rightholder-category.yml
> ...
> ```
> Phase 0 uses the `# rules` marker to distinguish two desync cases:
> - **Org section changed** → KB enriched by `chorus-feed` (normal, silent FULL PATH)
> - **YAML section changed, org section unchanged** → rules modified without `.org` update
>   (desync — ⚠️ warning surfaced, operator must review Rule Catalog alignment)
>
> Each template T1–T5 below carries a `# TEMPLATE: T<N> v<YYYY-MM-DD>` comment that
> `chorus-check` copies verbatim into the generated file (`Feed.pm`, `Agent/*.pm`,
> `Expert.pm`, `run.pl`). This makes it possible to identify which template version
> produced a given artefact without re-running `chorus-check`.
>
> ⛔ **Never edit generated artefacts (`Feed.pm`, `Agent/<Nom>.pm`, `Expert.pm`,
> `run.pl`) directly in a sandbox.** Any manual edit is silently overwritten the
> next time `chorus-check` regenerates the infrastructure (triggered by `.kb-hash`
> or `.template-hash` staleness). All fixes to generated artefact behaviour belong
> in this file (template source) — never in the sandbox copy.

---

## T1 — Feed.pm

```perl
# TEMPLATE: T1 v2026-11-14  (chorus-templates.md — do not edit this generated file)
package <Namespace>::Feed;

use strict;
use warnings;
use Chorus::Frame;
use JSON ();
use Exporter 'import';

our @EXPORT_OK = qw(load_projet);

# Input-required slots per type — slots that MUST be present in the project JSON at load time.
#
# ⛔ SOURCE OBLIGATOIRE : Phase 1.5 YAML scan uniquement (input_slots = all_known_slots − computed_slots).
#    NE PAS peupler depuis KB org "Slots d'entrée" — documentation seulement, pas source (ENG-056).
#
# Règles pour chaque slot S listé ici (au-delà de type_element) :
#   ✅ S apparaît dans un FIND filtre d'au moins une règle (la règle cible sur ce slot)
#   ✅ S n'est jamais écrit par un EFFET de règle ($f->set('S', ...))
#   ❌ S utilisé uniquement en CONDITION/EXCEPTION (defined $f->{S}) → PAS ici, la règle se garde elle-même
#   ❌ S est un slot calculé (verdict, motif, classement_resolu…) → PAS ici
#
# En cas de doute : utiliser [qw(type_element)] — un slot d'entrée manquant produit un verdict
# _a_confirmer traçable ; un slot calculé listé ici provoque un die() au chargement (ENG-056).
my %SLOTS_REQUIS = (
    '<type1>' => [qw(<slot_a> <slot_b>)],
    '<type2>' => [qw(<slot_a> <slot_c>)],
);

sub load_projet {
    my ($fichier) = @_;

    # JSON->new->utf8->decode() handles UTF-8 decoding from raw bytes itself
    # — open without ':utf8' to avoid double decoding (Wide character).
    open my $fh, '<', $fichier
        or die "Impossible d'ouvrir $fichier : $!\n";
    my $json = do { local $/; <$fh> };
    close $fh;

    my $data = JSON->new->utf8->decode($json);
    my @frames;

    for my $elem (@{ $data->{elements} }) {
        my $id           = $elem->{id}           // die "Element without 'id'\n";
        my $type_element = $elem->{type_element} // die "Element '$id' without 'type_element'\n";

        my $requis = $SLOTS_REQUIS{$type_element};
        unless ($requis) {
            # type_element out-of-scope for this sandbox: skip without dying.
            # Partitioning elements by sandbox is the responsibility
            # of chorus-import-project (flag _hors_perimetre). This warn is
            # a safety net for mixed JSON files that somehow reach
            # run.pl despite partitioning.
            warn "type_element '$type_element' (element '$id') out-of-scope — skipped\n";
            next;
        }

        # _incomplet: 1 — element flagged as partially extracted by chorus-audit-import.
        # Required slots may be absent by design; skip the mandatory-slot die() and
        # load with whatever is present. Rules fire partially or not at all via
        # EXCEPTION guards on undef slots (e.g. EXCEPTION: 'not defined $f->{slot}').
        # ENG-039: without this guard, chorus-check enters an infinite loop on any
        # project JSON that contains an _incomplet element with a missing required slot.
        unless ($elem->{_incomplet}) {
            for my $slot (@$requis) {
                die "Slot '$slot' missing for '$id' (type_element=$type_element)\n"
                    unless defined $elem->{$slot};
            }
        }

        # type_element (agent 1 targeting slot) is guaranteed present by the
        # validation above.
        push @frames, Chorus::Frame->new(%$elem);
    }

    # Post-load: resolve *_ref slots (string ID -> Frame object).
    # Required for inter-Frame links declared in the project JSON
    # (work_ref, repertoire_ref, transferee_ref, etc.).
    # Without this pass, $f->get('work_ref') returns a string like
    # "PO-01-literary-work" instead of the Frame object — any rule that
    # calls ->get() on it crashes with "Can't locate method via package".
    # ⛔ Always use $f->set() (not $f->{slot} = ...) to keep %REPOSITORY consistent.
    {
        my %frame_by_id = map { $_->{id} => $_ } @frames;
        for my $f (@frames) {
            for my $slot_name (grep { /_ref$/ } keys %$f) {
                my $val = $f->{$slot_name};
                next unless defined $val && !ref($val);
                if (exists $frame_by_id{$val}) {
                    $f->set($slot_name, $frame_by_id{$val});
                }
            }
        }
    }

    return @frames;
}

1;
```

**Substitutions from the KBs:**
- `%SLOTS_REQUIS` ← **`input_slots` from `chorus-check` Phase 1.5** (YAML slot analysis).
  Phase 1.5 scans all `.yml` ACTION blocks for `$f->set('X', ...)` calls and derives
  mechanically which slots are input-required vs rule-computed.
  ⛔ Do NOT populate `%SLOTS_REQUIS` from the KB org `Slots d'entrée` lines directly —
  Phase 1.5 is the authoritative source; KB org annotations are documentation only.
  → Fallback (YAML absent): read `Slots d'entrée` from `Catalogue des Frames`; emit warning.

- **Guard ENG-056 — cross-check obligatoire avant d'écrire Feed.pm :**

  Pour chaque `type_element T` et chaque slot `S` listé dans `SLOTS_REQUIS{T}`
  (en excluant `type_element` lui-même), vérifier **les deux conditions** :

  ```
  Condition 1 — S doit apparaître dans au moins un FIND filtre de règle ciblant T :
    grep -rn "filtre:.*$S\|filtre.*$S" $SANDBOX/rules/*/  → au moins 1 résultat

  Condition 2 — S ne doit PAS être dans computed_slots[T] (Phase 1.5 Step 3) :
    grep -rn "set('$S'" $SANDBOX/rules/*/  → zéro résultat pour ce type T
  ```

  Si Condition 1 est fausse (**S uniquement dans CONDITION/EXCEPTION, jamais dans FIND filtre**) :
  ```
  ⚠️  ENG-056 : slot '<S>' pour type '<T>' est un slot de garde (CONDITION/EXCEPTION),
       pas un slot de ciblage (FIND filtre) → supprimer de SLOTS_REQUIS{T}
  ```

  Si Condition 2 est fausse (**S est un slot calculé par un EFFET**) :
  ```
  ⚠️  ENG-056 : slot '<S>' pour type '<T>' est écrit par une règle ACTION
       → supprimer de SLOTS_REQUIS{T}
  ```

  Après suppression(s), si `SLOTS_REQUIS{T}` ne contient plus que `type_element` :
  écrire `'<T>' => [qw(type_element)]` — ne pas omettre l'entrée.

  > **Règle de défaut :** quand Phase 1.5 indique `input_slots[T] = {type_element}`,
  > l'entrée correcte est toujours `[qw(type_element)]`, même si le KB org liste
  > des slots additionnels. Le KB org documente les slots *utiles* du corpus ;
  > SLOTS_REQUIS ne liste que les slots *obligatoires au chargement JSON*.

- agent 1 targeting slot comment ← `Slots de ciblage` section KB pos 1

---

## T2 — Agent/\<Nom\>.pm

```perl
# TEMPLATE: T2 v2026-10-11  (chorus-templates.md — do not edit this generated file)
package <Namespace>::Agent::<Nom>;

use strict;
use warnings;
use Chorus::Engine;
use Chorus::Frame;

# Business knowledge helpers — produced by chorus-feed
# Imported BEFORE loadRules() to be available in YAML EFFETs (eval)
use <Namespace>::Agent::<Nom>::Helpers qw(
    <helper1>
    <helper2>
);

# Shared helpers between agents (if present)
# use <Namespace>::Helpers::Shared qw(<helper_partage>);

use Exporter 'import';
our @EXPORT_OK = qw($agent);

our $agent;

sub build {
    my ($class, %opts) = @_;
    my $base = $opts{base_dir} // '.';

    $agent = Chorus::Engine->new(
        _IDENT      => '<Nom>',
        _MAX_CYCLES => $opts{max_cycles} // 200,  # infinite loop safeguard
                                                   # — fallback only; max_cycles is normally
                                                   # always passed explicitly by run.pl (T5)
                                                   # ⛔ do NOT recalibrate this proportionally to
                                                   # N_frames/N_rules — see T5's own max_cycles
                                                   # comment (chorus-check 2026-10 perf incident):
                                                   # cycle count needed to converge scales with
                                                   # bounded-wait retry depth, not element/rule
                                                   # count. 200 is a flat, empirically-verified
                                                   # default — re-bisect per-sandbox only if a
                                                   # specific KB uses a MAX_WAIT_CYCLES deeper
                                                   # than the typical 5, or longer CONDITION chains.
        # _LOCK_UNTIL_STABLE => 'Y',   # optional: skip this agent if a previous
                                       # agent already succeeded in the current
                                       # iteration (optimization)
    );

    # ⚠️ Inject helpers into Chorus::Engine BEFORE loadRules().
    # YAML EFFETs are eval'd inside Chorus::Engine — a simple `use ... qw(fn)`
    # in this module is not enough: the helper must be visible in the
    # Chorus::Engine namespace at eval time.
    # Mandatory pattern for any agent with Helpers.pm:
    {
        no strict 'refs';
        *{'Chorus::Engine::<helper1>'} = \&<helper1>;
        *{'Chorus::Engine::<helper2>'} = \&<helper2>;
    }

    $agent->loadRules("$base/rules/<slug>");

    # reorder() optional — sort rules by relevance after loadRules()
    # if the KB defines PREMISSES and an initial sort is beneficial:
    # $agent->reorder(sub {
    #     my ($r1, $r2) = @_;
    #     return 1  if $r1->_PREMISSES && $r1->_PREMISSES->{<slot_cle>};
    #     return -1 if $r2->_PREMISSES && $r2->_PREMISSES->{<slot_cle>};
    #     return 0;
    # });

    # pause() optional — disable the agent until an external condition
    # calls $agent->wakeup():
    # $agent->pause() if $opts{deferred};

    return $agent;
}

1;
```

**Substitutions:** `<Nom>`, `<slug>` from `index.org` —
one `*{'Chorus::Engine::fn'} = \&fn` per helper listed in `@EXPORT_OK` of `Helpers.pm`.
If `Helpers.pm` absent for this agent → omit the `use ... ::Helpers` block and the typeglob injection.

---

## T3 — Termination rule (mandatory)
<!-- TEMPLATE: T3 v2026-10-11 — pure Perl addrule or YAML rule, not a standalone file -->

> ⛔ **MANDATORY for every pipeline.**
> `Chorus::Expert::process()` terminates **only** on `BOARD->{SOLVED}`, `BOARD->{FAILED}`,
> or `max_iter` reached. It does **NOT** stop automatically when no rules fire — without an
> explicit termination mechanism every pipeline runs until `max_iter`, regardless of whether
> all slots have been computed. Use either the pure Perl `addrule` pattern below (added in
> the last agent's `build()`) or the equivalent YAML rule variant.

**Option A — Pure Perl `addrule` (added after `loadRules()` in the last agent's `build()`):**

```perl
$agent->addrule(
    _ID    => 'global-termination',
    _SCOPE => {
        # Target a slot written by the last substantive rule of this agent
        e => sub { [ Chorus::Frame::fmatch(slot => '<last_agent_output_slot>') ] },
    },
    _APPLY => sub {
        my %opts = @_;
        # Verify all BOARD pipeline gates are set (agents upstream are done)
        return unless $SELF->BOARD->{'<pipeline_done_1>'}
                   && $SELF->BOARD->{'<pipeline_done_2>'};
        # Idempotence guard
        return if $SELF->BOARD->{'pipeline_solved'};
        $SELF->BOARD->{'pipeline_solved'} = 1;
        $agent->solved();   # $agent captured as closure — correct
        return 1;
    },
);
```

**Option B — YAML rule (R-last file in the last agent's rules dir, e.g. `R99-global-termination.yml`):**

```yaml
RULE: global-termination

FIND:
  e:
    attribut: <last_agent_output_slot>

CONDITION: |
  $SELF->BOARD->{'<pipeline_done_1>'} &&
  $SELF->BOARD->{'<pipeline_done_2>'} &&
  !$SELF->BOARD->{'pipeline_solved'}

ACTION: |
  $SELF->BOARD->{'pipeline_solved'} = 1;
  $SELF->solved();
  1
```

> `$SELF->solved()` works in YAML ACTION blocks (unlike pure Perl `addrule` where only the
> `$agent` closure works — see note below). Both patterns are equivalent at runtime.

**Flow controls available in `_APPLY` (pure Perl `addrule`):**
- `$agent->cut()`        → exits the current scope → next rule (same agent)
- `$agent->last()`       → exits the rule loop → next agent
- `$agent->replay()`     → restarts from the 1st rule of this agent
- `$agent->replay_all()` → restarts from the 1st agent
- `$agent->solved()`     → `BOARD->{SOLVED} = 'Y'` → immediate stop
- `$agent->failed()`     → `BOARD->{FAILED} = 'Y'` → immediate stop

> `$agent` **must be captured as a closure** — never use `$SELF->solved()` in a pure Perl `addrule()`.
> `$SELF` is the current rule-Frame, not the Engine agent.

---

## T4 — Expert.pm

```perl
# TEMPLATE: T4 v2026-10-11  (chorus-templates.md — do not edit this generated file)
package <Namespace>::Expert;

use strict;
use warnings;
use Chorus::Expert;
use Chorus::Frame;
use <Namespace>::Agent::<Nom1>;
use <Namespace>::Agent::<Nom2>;
# ... un use par agent dans l'ordre du pipeline

sub run {
    my ($class, %opts) = @_;
    my $base = $opts{base_dir} // '.';

    my $a1 = <Namespace>::Agent::<Nom1>->build(base_dir => $base, max_cycles => $opts{max_cycles});
    my $a2 = <Namespace>::Agent::<Nom2>->build(base_dir => $base, max_cycles => $opts{max_cycles});
    # ... dans l'ordre de #+PIPELINE_POS

    my $xprt = Chorus::Expert->new();
    # ⚠️ Bug connu : new() ignore ses arguments — forcer _MAX_ITER par affectation directe
    #
    # ⛔ Re-calibrated for performance: the
    # Engine::Expert default of 50_000 is a worst-case safeguard, not a
    # realistic per-project budget — combined with a generous max_cycles,
    # it can make a structurally non-converging project take an
    # excessive wall-clock time to actually report FAILED/TIMEOUT. A
    # converging pipeline normally stabilizes in well under 100 outer
    # iterations even for large projects; see run.pl's own max_iter
    # default below (T5) for the corresponding, empirically-verified value.
    $xprt->{_MAX_ITER} = $opts{max_iter} // 200;
    $xprt->register($a1, $a2);   # ordre = pipeline (#+PIPELINE_POS)

    # BOARD — shared state between all agents
    # Accessible in rules via: $agent->BOARD->{<key>}
    # Inter-agent usage examples:
    #   $a1->BOARD->{current_phase} = 'validation';   # set by a1
    #   $a2->BOARD->{current_phase}                   # read by a2
    # SOLVED and FAILED keys are reserved by the engine.
    # INPUT is set by process(): $agent->BOARD->{INPUT} = $input

    return $xprt->process($opts{input} // {});
}

1;
```

**Substitutions:** one `use` + one `->build()` per agent in `#+PIPELINE_POS` order.
Force `$xprt->{_MAX_ITER}` after `new()` (known bug: `new()` ignores its arguments).
Document BOARD inter-agent keys in `index.org`.

> ⚠ Do not confuse BOARD and Frames:
> - **Frame**: knowledge about a domain object (element, entity)
> - **BOARD**: shared execution state (global flags, counters, INPUT)

---

## T5 — run.pl

```perl
#!/usr/bin/env perl
# TEMPLATE: T5 v2026-11-11  (chorus-templates.md — do not edit this generated file)
use strict;
use warnings;
use utf8;   # decode UTF-8 literals in this source file (❌✅⚠️█░─ + accented corpus terms)

$| = 1;                       # autoflush — avoid losing buffered output if the
                               # process is killed (timeout, background execution)
binmode STDOUT, ':utf8';
binmode STDERR, ':utf8';

use FindBin qw($Bin);
use lib "$Bin/lib";                 # <Namespace>::*

use <Namespace>::Feed   qw(load_projet);
use <Namespace>::Expert;
use JSON             ();
use POSIX            qw(strftime);
use File::Basename   qw(dirname);

my $fichier = shift @ARGV
    or die "Usage : perl run.pl <fichier-project.json>\n";
-f $fichier or die "Fichier introuvable : $fichier\n";

# Feed — project data → Chorus Frames
my @elements = load_projet($fichier);
printf "Feed: %d element(s) loaded\n\n", scalar @elements;

# Calibrate _MAX_CYCLES — a flat, bounded ceiling, NOT proportional to
# project volume.
#
# ⛔ Re-calibrated for performance: an earlier
# version of this template used a per-element-proportional formula
# (N_frames × N_rules_total × D × 10, floor 10_000). This looks principled
# but is the WRONG SHAPE: empirically, the number of engine cycles actually
# needed to converge does NOT scale with element count × rule count — it
# scales with the bounded-wait retry depth used by any "aggregate — give up
# after N cycles if expected children never appear" rule pattern (see
# chorus-engine-yaml.md § Aggregate rule waiting on an "expected children"
# list — MAX_WAIT_CYCLES, typically 5) × the number of components that can
# be simultaneously stuck waiting, which is small and BOUNDED regardless of
# total element count. A project with hundreds of elements but no
# bounded-wait components converges in well under a second under any
# calibration; a project with a few dozen components stuck waiting on
# absent child Frames can take 10,000s of needlessly-calibrated cycles to
# report what is, in the end, a correct and legitimate non-convergence
# verdict (FAILED/TIMEOUT) several minutes later than necessary.
#
# Use a flat ceiling instead. 200 was empirically bisected as sufficient on
# a real-world sandbox's worst bounded-wait case (max_cycles=200 converged
# in ~25s; max_cycles=300 already failed to converge within 30s on that
# same case) — re-verify empirically for your own sandbox if its rules use
# a different MAX_WAIT_CYCLES value or deeper cross-rule dependency chains,
# but do NOT default back to a per-element-proportional formula.
my $max_cycles = $ENV{CHORUS_MAX_CYCLES} // 200;
my $max_iter   = $ENV{CHORUS_MAX_ITER}   // 200;

# Pipeline
my ($ok) = <Namespace>::Expert->run(
    base_dir   => $Bin,
    input      => { elements => \@elements },
    max_cycles => $max_cycles,
    max_iter   => $max_iter,
);

# Result slots to display (set by agents)
# ⚠️ Adapt @slots_resultat_display to the actual sandbox pipeline.
my @slots_resultat_display = qw(
    qualifie motif_refus
    <slot_ok_agent1> <motif_refus_agent1>
    <slot_ok_agent2> <motif_refus_agent2>
    statut_conformite raison_non_conformite
    besoin_<agent1> besoin_<agent2> besoin_conformite
);

# Optional-slot hints per type_element — used ONLY to explain *why* an element
# is Unprocessed (no rule's CONDITION was ever satisfied). These are distinct
# from %SLOTS_REQUIS in Feed.pm (mandatory slots — their absence already
# causes a die() at load time, long before this point). List here the
# *optional* slots that at least one rule's CONDITION checks for this type —
# derived from each agent's KB org "Inputs (slots read)" table, cross-referenced
# against %SLOTS_REQUIS to keep only the ones NOT already mandatory.
# ⚠️ Adapt to the actual sandbox pipeline — leave empty (no hint) rather than guess.
my %OPTIONAL_SLOT_HINTS = (
    '<type1>' => [qw(<optional_slot_a> <optional_slot_b>)],
    '<type2>' => [qw(<optional_slot_c>)],
);

# Fingerprint of the current KB rules state (rules/**/*.yml) — lets the report
# trace exactly which version of the KB produced this verdict. Non-fatal if
# `sha256sum`/`rules/` is unavailable (e.g. minimal/degraded environment).
my $kb_fingerprint = eval {
    my @yml = sort glob("$Bin/rules/*/*.yml");
    return 'n/a (no rules/ found)' unless @yml;
    require Digest::SHA;
    my $sha = Digest::SHA->new('sha256');
    for my $f (@yml) {
        open my $fh, '<', $f or next;
        $sha->addfile($fh);
        close $fh;
    }
    return $sha->hexdigest;
} // 'n/a (fingerprint failed)';
my $run_timestamp = strftime('%Y-%m-%d %H:%M:%S', localtime);

print "=" x 62 . "\n";
print "  COMPLIANCE REPORT — <Namespace>\n";
printf "  Run at   : %s\n", $run_timestamp;
printf "  KB hash  : %s\n", $kb_fingerprint;
print "=" x 62 . "\n\n";

my $n_conforme     = 0;
my $n_non_conforme = 0;
my $n_non_controle = 0;   # elements where no rule fired — ENG-119
my $n_non_traite   = 0;   # elements with unknown type_element (type inconnu)
my $n_incertain    = 0;   # elements flagged _a_confirmer: 1 in the project JSON —
                          # distinct from NON_CONTROLE: these DID get a verdict,
                          # but the terminology mapping behind it is uncertain.
my $n_discordances = 0;   # elements where expected_verdict (from -OK-/-KO- id
                          # convention, set by chorus-create-project) differs from
                          # the pipeline's actual verdict. Read by webapp + chorus-strengthen.

for my $e (@elements) {
    my $id   = $e->{id}   // '?';
    my $type = $e->{type_element} // $e->{type} // '?';
    my $stat = $e->{statut_conformite} // 'NON_CONTROLE';

    if    ($stat eq 'CONFORME')      { $n_conforme++ }
    elsif ($stat eq 'NON_CONFORME')  { $n_non_conforme++ }
    elsif ($stat eq 'NON_CONTROLE')  { $n_non_controle++ }
    else                             { $n_non_traite++ }
    $n_incertain++ if $e->{_a_confirmer};

    # Discordance: compare expected_verdict (if present) with actual verdict.
    # expected_verdict is set by chorus-create-project on -OK-/-KO- elements.
    # Uses $stat (statut_conformite) normalised: public_domain/protected → CONFORME.
    # NOT_CHECKED is excluded (intentionally out-of-scope, not a test case).
    if (defined $e->{expected_verdict} && $stat ne 'NOT_CHECKED' && $stat ne 'NON_CONTROLE') {
        my $actual = ($stat =~ /^CONFORME|^protected$|^public_domain$/) ? 'CONFORME'
                   : ($stat eq 'NON_CONFORME') ? 'NON_CONFORME'
                   : undef;
        $n_discordances++ if defined $actual && $e->{expected_verdict} ne $actual;
    }

    my $flag = $e->{_a_confirmer}        ? '❓'
             : $stat eq 'CONFORME'       ? '✅'
             : $stat eq 'NON_CONFORME'   ? '❌'
             : $stat eq 'NON_CONTROLE'   ? '⬜'
             : '⚠️ ';

    printf "  %s  [%s — %s]\n", $flag, $id, $type;

    my @res = grep { defined $e->{$_} } @slots_resultat_display;
    my $labels = ref($e->{_labels}) eq 'HASH' ? $e->{_labels} : {};
    for my $slot (@res) {
        next if $slot eq 'raison_non_conformite';
        my $label_suffix = exists $labels->{$slot} ? "  ← «$labels->{$slot}»" : "";
        # ⛔ A result slot can hold a reference, not just a scalar — e.g. a
        # Helper-returned arrayref (applicable_codes), a hashref (pier_dimensions,
        # cladding_fixing_spec-style structured data), or a blessed Chorus::Frame
        # (a *_ref slot resolved to its target, or any hashref auto-promoted by
        # Chorus::Frame::blessToFrame once passed through $f->set()). Printing it
        # raw with %s either stringifies to an unhelpful "HASH(0x...)"/"ARRAY(0x...)"
        # or, for a blessed Frame, still "works" as a %s but hides the data the
        # reader actually wants. Always stringify explicitly — never assume scalar.
        my $val = $e->{$slot};
        if (ref($val) eq 'ARRAY') {
            $val = join(',', @$val);
        } elsif (ref($val) eq 'HASH') {
            $val = join(',', map { "$_=" . ($val->{$_} // '') } sort grep { !/^_/ } keys %$val);
        } elsif (ref($val)) {
            # Blessed Chorus::Frame (e.g. resolved *_ref, or an auto-promoted
            # hashref) — Frame slots are read via get(), not hash-key access.
            $val = join(',', map { "$_=" . ($val->get($_) // '') } grep { !/^_/ } keys %$val);
        }
        printf "       %-32s : %s%s\n", $slot, $val, $label_suffix;
    }
    if (defined $e->{raison_non_conformite}) {
        printf "       %-32s : %s\n", '→ raison', $e->{raison_non_conformite};
    }
    # Traceability — _rule_trace (if the rules that fired on this Frame
    # published to it, per `chorus-engine-yaml.md § Rule Documentation Standard`
    # traceability convention). Cumulative arrayref — every contributing rule
    # PUSHES its own { rule_id, corpus_ref } entry rather than overwriting a
    # single slot, so an aggregation rule (e.g. "publish-*" with no article of
    # its own) never erases the specific normative rule that actually produced
    # the verdict. Absent on sandboxes whose YAML rules predate this
    # convention — degrades silently (no lines printed).
    #
    # Display strategy (hybrid — avoids drowning the useful references in
    # repeated generic aggregation lines on pipelines with 4-8 chained rules
    # per Frame):
    #   1. One compact "→ chain" line — the full rule_id sequence, always shown
    #      (useful to debug execution order even for aggregation-only steps).
    #   2. One "→ §..." line per entry, but ONLY for entries whose corpus_ref
    #      carries a *specific* normative reference — i.e. excluding generic
    #      aggregation markers (matched via a language-agnostic regex on the
    #      parenthesised suffix: "(agrégation ...)" / "(aggregation ...)").
    #      The full trace (including aggregation entries) always remains in
    #      the JSON report — this filtering is a text-display convenience only.
    if (ref($e->{_rule_trace}) eq 'ARRAY' && @{ $e->{_rule_trace} }) {
        my @trace = @{ $e->{_rule_trace} };
        printf "       %-32s : %s\n", '→ chain',
            join(' → ', map { $_->{rule_id} } @trace);
        for my $step (@trace) {
            my $ref = $step->{corpus_ref} // '';
            next if $ref =~ /\(agr[ée]gation\b/i || $ref =~ /\(aggregation\b/i;
            printf "       %-32s : %s  (%s)\n", '→ rule', $ref, $step->{rule_id};
        }
    }
    if ($stat eq 'NON_CONTROLE') {
        my $hints = $OPTIONAL_SLOT_HINTS{$type} // [];
        my @missing = grep { !defined $e->{$_} } @$hints;
        if (@missing) {
            printf "       %-32s : %s\n", '→ likely missing (optional)', join(', ', @missing);
        } elsif (@$hints) {
            printf "       %-32s : %s\n", '→ note', 'all known optional slots present — check rule CONDITION order/dependency chain instead';
        }
    }
    print "\n";
}

# ── Block 1: Compliance rate ──────────────────────────────────────────────
# ENG-120 : formule corrigée — NON_CONTROLE exclus du dénominateur
# Dénominateur = conformes + non-conformes + sous réserve (_a_confirmer)
my $n_total     = scalar @elements;
my $n_evaluated = $n_conforme + $n_non_conforme + $n_incertain;
my $taux        = $n_evaluated ? int(0.5 + 100 * $n_conforme / $n_evaluated) : undef;
my $taux_pct    = $taux // 0;
my $bar_ok      = int($taux_pct / 5);
my $bar_ko      = 20 - $bar_ok;
my $barre       = '█' x $bar_ok . '░' x $bar_ko;

print "─" x 62 . "\n";
if (defined $taux) {
    printf "  Taux de conformité : %d%%  (%d / %d éléments évalués)\n", $taux, $n_conforme, $n_evaluated;
} else {
    printf "  Taux de conformité : N/A  (aucun élément évalué)\n";
}
printf "  ✅  %d conformes vérifiés\n",          $n_conforme;
printf "  ⚠️   %d sous réserve (_a_confirmer)\n", $n_incertain  if $n_incertain;
printf "  ❌  %d non conformes\n",                $n_non_conforme;
printf "  ⬜  %d non évalués (aucune règle applicable)\n", $n_non_controle;
printf "  ⚠️   %d type inconnu\n",               $n_non_traite  if $n_non_traite;
printf "  Discordances   : %d\n",                $n_discordances;
printf "  [%s]  %d%%\n", $barre, $taux_pct;
printf "  Pipeline       : %s\n", $ok ? 'SOLVED ✅' : 'FAILED/TIMEOUT ❌';
print "─" x 62 . "\n";

# ── Persist a structured JSON report (in addition to the text report above) ─
# Enables scripted post-processing / CI integration / run-to-run diffing
# without re-parsing the human-readable text output.
#
# Written into reports/ alongside the project file being processed (e.g.
# workspace/<entity>/reports/), NOT at the sandbox root ($Bin) — this is the
# layout expected by the Chorus Web app (see chorus-web/chorus.js §
# scanFlatProject, which locates run-report-*.json via the project_file
# field and groups it with the project's other reports under
# workspace/<entity>/reports/).
{
    my $reports_dir = dirname($fichier) . "/reports";
    unless (-d $reports_dir) {
        mkdir $reports_dir or warn "Could not create $reports_dir: $!\n";
    }
    # Fix (2026-11-04): reuse $run_timestamp captured at pipeline launch
    # (before the full agent/element processing loop) rather than calling
    # localtime() again here — a second call drifts several seconds past
    # the "Run at" time printed in the console header, since report writing
    # only happens after the full run completes. Do NOT revert this to a
    # fresh strftime(...,localtime) call.
    # Produce YYYYMMDD-HHMMSS format so scanner.js can link this run-report
    # to its explain-*.md / synthese-*.md siblings via the shared timestamp.
    # The scanner regex /-(\d{8}-\d{6})\.json$/ requires the hyphen between
    # date and time parts — without it linking silently fails and explain/
    # synthese appear as detached entries in the Aperçu tab (ENG-039).
    (my $ts = $run_timestamp) =~ s/[^0-9]//g;  # strip separators: '20261104112854'
    substr($ts, 8, 0) = '-';                     # insert hyphen:    '20261104-112854'
    my $out_path = "$reports_dir/run-report-$ts.json";

    my @elements_json = map {
        my $e = $_;
        # ⛔ A result slot (incl. verdict_of($e)'s return value) can be a
        # reference — arrayref (e.g. applicable_codes), hashref, or a blessed
        # Chorus::Frame (any hashref auto-promoted by Chorus::Frame::
        # blessToFrame once passed through $f->set() — this includes a
        # resolved *_ref slot). JSON->encode dies on any blessed hashref
        # unless explicitly unblessed first ("encountered object ... neither
        # allow_blessed ... enabled") — stringify defensively before encoding,
        # for BOTH the dedicated `verdict` key below AND every slot pulled in
        # by the trailing @slots_resultat_display map (a type_element whose
        # verdict slot is itself a list/struct, not just pier_dimensions-style
        # ad hoc hashrefs, would otherwise crash the whole --all batch run).
        my $stringify_ref = sub {
            my ($v) = @_;
            return $v unless ref $v;
            return join(',', @$v)                                         if ref($v) eq 'ARRAY';
            return join(',', map { "$_=" . ($v->{$_} // '') } sort grep { !/^_/ } keys %$v) if ref($v) eq 'HASH';
            # Blessed Chorus::Frame — read via get(), not hash-key access.
            return join(',', map { "$_=" . ($v->get($_) // '') } grep { !/^_/ } keys %$v);
        };
        {
            id            => $e->{id},
            type_element  => $e->{type_element} // $e->{type},
            verdict       => $stringify_ref->(exists &verdict_of ? verdict_of($e) : ($e->{statut_conformite} // 'NON_CONTROLE')),
            a_confirmer   => $e->{_a_confirmer} ? JSON::true : JSON::false,
            (defined $e->{expected_verdict} ? (expected_verdict => $e->{expected_verdict}) : ()),
            # Traceability — populated only if at least one rule that fired on
            # this element published to _rule_trace (see chorus-engine-yaml.md
            # § Rule Documentation Standard). Cumulative arrayref of
            # { rule_id, corpus_ref }.
            # ⛔ MUST be deep-copied into plain hashrefs before JSON encoding —
            # Chorus::Frame::blessToFrame() recursively re-blesses ANY hashref
            # stored via $f->set() into a Chorus::Frame object (see
            # chorus-frame-advanced.md § blessToFrame), including each
            # { rule_id, corpus_ref } entry pushed onto _rule_trace. JSON->encode
            # dies ("encountered object ... neither allow_blessed ... enabled")
            # on a blessed hashref unless explicitly unblessed first — never pass
            # $e->{_rule_trace} straight through.
            (ref($e->{_rule_trace}) eq 'ARRAY' && @{ $e->{_rule_trace} }
                ? (_rule_trace => [ map { +{ rule_id => $_->{rule_id}, corpus_ref => $_->{corpus_ref} } }
                                     @{ $e->{_rule_trace} } ])
                : ()),
            (map { defined $e->{$_} ? ($_ => $stringify_ref->($e->{$_})) : () } @slots_resultat_display),
        }
    } @elements;

    my $report = {
        generated_at    => $run_timestamp =~ s/ /T/r,   # reuse launch-time timestamp (see $ts fix above) — do not call localtime() again here
        project_file    => $fichier,
        kb_fingerprint  => $kb_fingerprint,
        pipeline_solved => $ok ? JSON::true : JSON::false,
        n_total         => $n_total,
        n_conforme      => $n_conforme,
        n_non_conforme  => $n_non_conforme,
        n_non_controle  => $n_non_controle,
        n_non_traite    => $n_non_traite,
        n_incertain     => $n_incertain,
        n_evaluated     => $n_evaluated,
        n_discordances  => $n_discordances,
        taux_conformite => defined($taux) ? $taux : JSON::null,
        elements        => \@elements_json,
    };

    if (open my $jfh, '>:utf8', $out_path) {
        print $jfh JSON->new->utf8(0)->canonical->pretty->encode($report);
        close $jfh;
        printf "  JSON report    : %s\n", $out_path;
        print "─" x 62 . "\n";
    } else {
        warn "Could not write JSON report to $out_path: $!\n";
    }
}

# ── Block 2: Validation process — traversal by agent ──────────────────────
# Adapt @pipeline_def to the sandbox's index.org:
#   [ label, slot_ciblage, slot_resultat_ok ]
{
    my @pipeline_def = (
        [ '<Agent1>', 'besoin_<agent1>', '<slot_ok_agent1>' ],
        [ '<Agent2>', 'besoin_<agent2>', '<slot_ok_agent2>' ],
        [ 'Conformite', 'besoin_conformite', 'statut_conformite' ],
    );

    print "\n  Validation process — traversal by agent\n";
    print "  " . "─" x 58 . "\n";
    printf "  %-16s  %7s  %6s  %6s  %5s\n", 'Agent', 'Targeted', 'OK', 'KO', 'NA';
    print "  " . "─" x 58 . "\n";

    for my $def (@pipeline_def) {
        my ($label, $slot_cible, $slot_res) = @$def;
        my @cibles   = grep { defined $_->{$slot_cible} } @elements;
        my $n_cibles = scalar @cibles;
        my ($n_ok, $n_ko, $n_na) = (0, 0, 0);
        for my $e (@cibles) {
            my $res = $e->{$slot_res} // '';
            if    ($res eq 'NA')                              { $n_na++ }
            elsif ($res =~ /^(OUI|CONFORME|1)$/i)            { $n_ok++ }
            elsif ($res =~ /^(NON|NON_CONFORME|KO)$/i)       { $n_ko++ }
            elsif ($slot_res eq 'statut_conformite') {
                if    ($res eq 'CONFORME')     { $n_ok++ }
                elsif ($res eq 'NON_CONFORME') { $n_ko++ }
            }
        }
        printf "  %-16s  %7d  %6s  %6s  %5s\n",
            $label, $n_cibles,
            $n_ok ? $n_ok : '-',
            $n_ko ? $n_ko : '-',
            $n_na ? $n_na : '-';
    }
    print "  " . "─" x 58 . "\n";

    # Path of each element through agents
    print "\n  Validation path per element\n";
    print "  " . "─" x 58 . "\n";
    for my $e (@elements) {
        my $id   = $e->{id}   // '?';
        my $stat = $e->{statut_conformite} // '';
        my $flag = $stat eq 'CONFORME'      ? '✅'
                 : $stat eq 'NON_CONFORME'  ? '❌'
                 : $stat eq 'NON_CONTROLE'  ? '⬜'
                 : '⚠️ ';
        my @chemin;
        for my $def (@pipeline_def) {
            my ($label, $slot_cible, $slot_res) = @$def;
            next unless defined $e->{$slot_cible};
            my $res = $e->{$slot_res} // '?';
            my $res_short = $res =~ /^(OUI|CONFORME|1)$/i      ? '✓'
                          : $res =~ /^(NON|NON_CONFORME|KO)$/i ? '✗'
                          : $res eq 'NA'                        ? '–'
                          : '?';
            push @chemin, "$label($res_short)";
        }
        printf "  %s  %-18s  %s\n", $flag, $id, join(' → ', @chemin);
    }
    print "  " . "─" x 58 . "\n";
}

# ── Block 3: Distribution by element type ─────────────────────────────────
{
    my (%ok_par_type, %ko_par_type, %tous_types);
    for my $e (@elements) {
        my $type = $e->{type_element} // $e->{type} // '?';
        $tous_types{$type}++;
        my $stat = $e->{statut_conformite} // '';
        if    ($stat eq 'CONFORME')     { $ok_par_type{$type}++ }
        elsif ($stat eq 'NON_CONFORME') { $ko_par_type{$type}++ }
    }
    print "\n  Distribution by element type\n";
    print "  " . "─" x 46 . "\n";
    printf "  %-30s  %5s  %5s\n", 'Type', '✅', '❌';
    print "  " . "─" x 46 . "\n";
    for my $t (sort keys %tous_types) {
        printf "  %-30s  %5d  %5d\n",
            $t,
            $ok_par_type{$t} // 0,
            $ko_par_type{$t} // 0;
    }
    print "  " . "─" x 46 . "\n";
}

# ── Block 4: Non-conformity summary ───────────────────────────────────────
# Best-effort severity split: blocking (violates a named "Règle*"/"Rule*"
# threshold) vs informative reserve (an unfollowed "Reco*"/"Recommendation*").
# Heuristic only — inferred from the motif text itself (KB naming convention
# already uses these prefixes in every ⛔/Règle* vs Reco* rule documented in
# each agent's KB org "Rule Catalogue"). Never treat this as authoritative:
# a motif that doesn't match either pattern is left unclassified (⚠️), not
# silently downgraded to "informative".
{
    my @nc;
    for my $e (@elements) {
        push @nc, $e if ($e->{statut_conformite} // '') eq 'NON_CONFORME';
    }
    if (@nc) {
        my (@blocking, @informative, @unclassified);
        for my $e (@nc) {
            my $raison = $e->{raison_non_conformite}
                      // $e->{motif_refus}
                      // '(reason not specified)';
            if    ($raison =~ /\b(Règle|Regle|Rule)[A-ZÀ-Ÿ]/)     { push @blocking,     $e }
            elsif ($raison =~ /\b(Reco|Recommandation|Recommendation)[A-ZÀ-Ÿ]/) { push @informative, $e }
            else                                                    { push @unclassified, $e }
        }

        my $print_group = sub {
            my ($label, $icon, $list) = @_;
            return unless @$list;
            print "\n  $label\n";
            print "  " . "─" x 58 . "\n";
            for my $e (@$list) {
                my $id   = $e->{id}   // '?';
                my $type = $e->{type_element} // $e->{type} // '?';
                my $raison = $e->{raison_non_conformite}
                          // $e->{motif_refus}
                          // '(reason not specified)';
                # Responsible rule — search _rule_trace for the entry whose
                # corpus_ref cites the same normative identifier (RuleXxx/
                # RecoXxx) already extracted from the reason text above.
                # ⚠️ Do NOT take "the last non-aggregation entry": on a chain
                # with several specific rules, that would point to whichever
                # rule happened to run last in the chain, not the one that
                # actually wrote THIS reason.
                my $rule_suffix = '';
                if (ref($e->{_rule_trace}) eq 'ARRAY'
                    && (my ($ident) = $raison =~ /\b((?:Règle|Regle|Rule|Reco)[A-Za-zÀ-ÿ]*)/)) {
                    for my $step (@{ $e->{_rule_trace} }) {
                        next unless defined $step->{corpus_ref};
                        next unless index($step->{corpus_ref}, $ident) >= 0;
                        $rule_suffix = "  [$step->{rule_id}]";
                        last;
                    }
                }
                printf "  %s  %-18s [%s]%s\n      %s\n\n", $icon, $id, $type, $rule_suffix, $raison;
            }
            print "  " . "─" x 58 . "\n";
        };

        print "\n  Non-conformity summary\n";
        $print_group->('Blocking (Règle* threshold violated)',      '❌', \@blocking);
        $print_group->('Informative reserve (Reco* not followed)',  '⚠️ ', \@informative);
        $print_group->('Unclassified (motif pattern not recognised)', '❔', \@unclassified);
    }
}
```

**Substitutions:**
- `<Namespace>` ← from `index.org`
- `@slots_resultat_display` ← result slots from the pipeline KB (statut_conformite, raison_non_conformite, motif_refus, besoin_*, etc.)
- `@pipeline_def` ← one entry per agent: `[ label, slot_ciblage, slot_resultat_ok ]` from `index.org` pipeline table
- `%OPTIONAL_SLOT_HINTS` ← per `type_element`, the list of *optional* slots read by
  at least one rule's `CONDITION` (from each agent's KB org "Inputs (slots read)"
  table), **minus** whatever is already in `%SLOTS_REQUIS` (`Feed.pm`) — those are
  mandatory and their absence already causes a `die()` at load time, so they can
  never explain an Unprocessed element. Leave the type's entry absent (not an
  empty arrayref) if no useful hint can be derived — the template falls back to
  silence rather than guessing.

**Traceability (`_rule_trace`):** if the sandbox's YAML rules push an entry onto
a cumulative `_rule_trace` arrayref at the top of their `ACTION` (per
`chorus-engine-yaml.md § Rule Documentation Standard` — mechanically derived
from each rule's `RULE:`/`REGLE:` field and `# CORPUS:` header line):

```perl
my $trace = $f->get('_rule_trace') // [];
push @$trace, { rule_id => '<id>', corpus_ref => '<corpus>' };
$f->set('_rule_trace', $trace);
```

`run.pl` displays one `→ rule` line per entry under each element, in
application order, and persists the whole arrayref in the JSON report.
⛔ **Do not use a plain scalar slot (`_rule_id`/`_corpus_ref`) for this** — when
several rules fire on the same Frame (the common case: a `check-*` rule
computing a specific verdict, followed by a `publish-*`/aggregation rule with
no article of its own), a scalar `set()` silently overwrites the previous
rule's reference with the last rule's — typically the generic aggregation
rule, hiding the actual normative article that drove the verdict. The
cumulative arrayref preserves the full chain. The template reads `_rule_trace`
opportunistically (`ref(...) eq 'ARRAY' && @{...}`) for backward compatibility
with sandboxes generated before this convention existed, but **for any rule
generated from this point forward, pushing to `_rule_trace` is mandatory** —
see `chorus-engine-yaml.md` checklist. A silent-degradation fallback at the
template level is a safety net for legacy sandboxes, not a license to skip the
convention in newly generated rules.

**Non-conformity motif fallback (`generic_motif_from_trace`):** a rule's
`ACTION` is expected to write an explicit `non_conformity_motif` whenever it
resolves a verdict slot to a failing value (mandatory per
`chorus-engine-yaml.md` checklist). As a safety net for rules that still omit
it (legacy sandboxes, or a rule generated before this checklist item existed),
`run.pl`'s T5 template includes a mechanical fallback, derived from the last
`_rule_trace` entry rather than left as a bare `verdict=$v`:

```perl
sub generic_motif_from_trace {
    my ($e, $v) = @_;
    if (ref($e->{_rule_trace}) eq 'ARRAY' && @{ $e->{_rule_trace} }) {
        my $last = $e->{_rule_trace}[-1];
        my $rule_id    = $last->{rule_id}    // '?';
        my $corpus_ref = $last->{corpus_ref} // '?';
        return "verdict=$v — last rule applied: $rule_id ($corpus_ref)";
    }
    return "verdict=$v";
}
```

Used both in Block 4 (console "Non-conformity summary") and in the JSON
report's `@elements_json` map, in place of the old bare `"verdict=$v"`
fallback:

```perl
my $motif = $e->{non_conformity_motif} // generic_motif_from_trace($e, $v);
```

```perl
# In @elements_json, alongside the _rule_trace block above:
(!defined($e->{non_conformity_motif})
    && $v ne 'NON_CONTROLE'
    && !is_ok_verdict($e->{type_element}, $v)
    ? (non_conformity_motif => generic_motif_from_trace($e, $v))
    : ()),
```

This fallback is strictly inferior to a rule-authored motif (it cannot state
the actual numeric values that caused the failure — only the rule_id/article
that last touched the element) — it exists purely so that no non-conformity
is ever left with nothing more informative than a bare `verdict=NO`.
**Observed in practice:** 8 of 10 non-conformity
rules in a 222-element coverage test published only a binary verdict with no
motif text at all — `chorus-check --explain` could report nothing more than
"Reason: none recorded" for 80% of the non-conformities, even though
`_rule_trace` (once retrofitted) proved the engine knew exactly which rule and
article was responsible.

**JSON report:** written unconditionally to `$SANDBOX/reports/run-report-<timestamp>.json`
(directory auto-created if absent) on every `perl run.pl` execution — no
substitution needed, this block is sandbox-agnostic. Do not add it to
`.gitignore`/commit exclusions manually; treat it like other local run
artefacts (`agent/.kb-hash`, `agent/sessions/`) per the sandbox's own
`.git/info/exclude` policy.

**Rule:** `run.pl` contains **no hardcoded data** — all project input comes from the JSON argument.

> ⚠️ **`use utf8;` + `binmode` — mandatory, not optional.** Without these three
> lines, any sandbox whose corpus/KB uses accented characters (French corpus is
> the common case) combined with the Unicode report symbols above (`❌✅⚠️█░─`)
> will silently mojibake (`Wide character in printf` warnings + garbled accents
> in `motif_*` strings, especially any string that transited through
> `JSON->new->utf8->decode()` in `Feed.pm` — those carry the UTF-8 flag, while
> raw `print "❌"` literals in `run.pl` do not, unless `use utf8;` is present).
> Found and fixed during `chorus-check` on a corpus with accented characters
> — generalised here to prevent recurrence.
> `$| = 1` is a separate, unrelated fix: without autoflush, output is lost if the
> process is killed mid-run (timeout, background execution) — makes diagnosing
> a hung/looping pipeline much harder.

### T5 variant — multi-type-per-agent dispatch (Block 1/2/3/4)

> **When to use:** the sandbox's agents do **not** each write a single dedicated
> result slot (`statut_conformite`) on a Frame targeted via one `besoin_<agent>`
> flag. Instead, one or more agents target **multiple `type_element` values**
> on a **shared Frame class** (e.g. `mecanisme_crypto` reused by two different
> agents with disjoint `type_element` sets, each writing the *same* slot name
> `conforme` — see `chorus-engine-infra.md §2` Multi-Specialty Pattern) and/or
> different agents publish their final verdict under **different slot names**
> (`qualite_alea`, `conforme`, `statut_cle`, …) rather than a single uniform
> `statut_conformite`.
>
> In this case, the base T5 Blocks 1–4 (which assume one `statut_conformite`
> slot and one `[label, slot_ciblage, slot_resultat_ok]` triple per agent)
> cannot be substituted directly — build two dispatch tables instead, derived
> from `index.org`'s `Pipeline global` table and each agent's KB org `Outputs
> (slots written)` section:

```perl
# One entry per type_element known to the pipeline (from each agent's KB org
# "Frame catalogue" — union of all type_element values across all agents).
#
# ⛔ ENG-054 — ALWAYS use explicit 'key' => 'value' pairs below.
# NEVER use: map { $_ => 'verdict_xxx' } qw(type_a type_b ...)
# Perl may parse { $_ => '...' } as a hash reference, not a code block,
# when multiple map calls appear in a hash initialisation — all types
# silently inherit the value of the FIRST map. The bug passes perl -c.
# Correct form: one explicit 'type_element' => 'slot_verdict' per line.
my %VERDICT_SLOT = (
    '<type_a>' => '<slot_verdict_agent_1>',   # e.g. qualite_alea
    '<type_b>' => '<slot_verdict_agent_2>',   # e.g. conforme (shared Frame class)
    '<type_c>' => '<slot_verdict_agent_2>',   # same slot, different type — same agent
    '<type_d>' => '<slot_verdict_agent_N>',   # e.g. statut_cle (terminal agent)
);

sub verdict_of {
    my ($e) = @_;
    my $type = $e->{type_element} // '?';
    my $slot = $VERDICT_SLOT{$type} or return '(type inconnu)';
    return $e->{$slot} // 'NON_CONTROLE';   # ENG-119: no rule fired → NON_CONTROLE
}
```

Then in the per-element loop and in **Block 1** (compliance rate), replace every
`$e->{statut_conformite} // '(unprocessed)'` with `verdict_of($e)`.

> The `_a_confirmer` flag/❓ handling (added to the base template above) is
> **orthogonal** to `verdict_of($e)` — keep it unchanged: `_a_confirmer` lives
> on the project JSON element itself (`$e->{_a_confirmer}`), independent of
> which `type_element`/verdict slot dispatch table resolves the verdict.
>
> Likewise, the `%OPTIONAL_SLOT_HINTS` "likely missing (optional)" hint (also
> added to the base template) needs no change here — it keys off `type_element`
> directly, same as `%VERDICT_SLOT`, so it applies unchanged once `$stat eq
> '(unprocessed)'` is replaced with the equivalent check on `verdict_of($e)`.

In **Block 2** (validation process by agent), replace the `[label, slot_ciblage,
slot_resultat_ok]` triples with `[label, \@types_targeted_by_this_agent]` (the
list of `type_element` values this agent's rules target, from its KB org
`Targeting slots` section) and filter elements by `type_element` membership
instead of `defined $_->{$slot_cible}`:

```perl
my @pipeline_def = (
    [ '<Agent1>', [qw(<type_a>)] ],
    [ '<Agent2>', [qw(<type_b> <type_c> ...)] ],   # one agent, several types
    [ '<AgentN>', [qw(<type_d>)] ],                 # terminal agent
);
# ...
my %type_ok = map { $_ => 1 } @$types;
my @cibles  = grep { $type_ok{ $_->{type_element} // '' } } @elements;
```

⛔ **Common pitfall:** do not write `grep { $type_ok{ $e->{type_element} } }` —
`grep`'s implicit loop variable is `$_`, not `$e`; using an outer-scope `$e`
either crashes (`Global symbol "$e" requires explicit package name`, `use
strict` catches it — always run `perl -c run.pl` before executing) or silently
matches nothing if `$e` happens to be declared elsewhere in scope.

**Blocks 3 and 4** need no structural change beyond substituting `verdict_of($e)`
for `$e->{statut_conformite}` wherever the base template reads that slot directly.

---

## T6 — README.org `* Coverage` grammar

> **Loaded by:** `chorus-feed` Phase 6.5 Step 3 (Coverage report) — referenced from there.
> **Purpose:** verbatim copy-paste template for the `* Coverage` section of `README.org`.
>
> ⛔ **Ce format est un contrat de parsing, pas une convention stylistique.**
> Il est consommé mécaniquement par trois systèmes — toute déviation entraîne
> une invisibilité silencieuse dans la webapp (aucune erreur levée) :
>
> | Système | Regex / clé utilisée |
> |---------|----------------------|
> | `chorus-web` `parseSandboxReadme()` | `^\*{2}\s+[✅⏭⛔]\s+(Integrated\|Deferred\|Out of scope)` |
> | `scripts/corpus-inventory.py` Step 1d | même regex + `Corpus :` (avec espace avant `:`) |
> | `chorus-feed` Phase 6.5 Step 4b SP check | compte les `** ✅ Integrated` et `** ⏭ Deferred` |
>
> **Trois règles absolues :**
> 1. `** ✅ Integrated` doit être suivi de ` — <label>` (tiret em, espace, texte libre).
>    Sans ce ` — label`, `dashMatch` échoue → `label = ''` → ligne visible mais vide dans la webapp.
> 2. `Corpus :` (avec espace avant `:`) doit apparaître seul sur la ligne suivante du `**`.
>    C'est la seule façon pour `corpus-inventory.py` de relier une entrée Coverage à son fichier source.
> 3. Le contenu détaillé sous chaque `**` doit être une **table org** `| col | col |`.
>    De la prose libre est ignorée par le parser — elle n'apparaît pas en foldable lines dans la webapp.
>
> ⛔ **Vérification obligatoire après écriture** — exécuter immédiatement après tout
> `eca__write_file` / `eca__edit_file` sur `README.org` (voir
> `chorus-feed-coverage.md § Step 3c — Grammar self-check`) :
> ```bash
> grep -n "^\*\* " $SANDBOX/README.org
> ```
> Toute ligne ne commençant pas par `** ✅ Integrated`, `** ⏭ Deferred`,
> `** ⛔ Out of scope`, `** 🧮`, `** 🔍`, `** ⚠️` ou `** Next step`
> → **STOP, réécrire avant de continuer**.

### Template complet (à copier-coller, remplacer les `<…>`)

```org
* Coverage

** ✅ Integrated — <agent-slug> (<N> rules / <N> helpers)
   Corpus : corpus/<NNN>-<slug>.md        ← optionnel mais recommandé (requis par corpus-inventory.py)
   | Section / Article corpus              | Artefact généré                              |
   |---------------------------------------+----------------------------------------------|
   | §<ref> — <title>                      | R<NN>-<slug>.yml                             |
   | Table <N> — <title> (HELPER-SOURCE)   | Helper: <function_name>()                    |

** ⏭ Deferred — <agent-slug> (<N> sections)
   | Section / Article     | Reason          | retry-note                        | Suggested new rule / agent |
   |-----------------------+-----------------+-----------------------------------+----------------------------|
   | §<N> — <title>        | <reason>        | <blank or Step-2b failure reason> | <RNN-slug or new-agent>    |

** ⛔ Out of scope — <label> (<N> sections)
   | Section / Article     | Reason                                     |
   |-----------------------+--------------------------------------------|
   | §<N> — <title>        | informative / external-norm / procedural   |
```

> Sections `🧮 Helper-source pending`, `🔍 UNSCANNED`, `⚠️ CORPUS: unresolved`
> et `** Next step` : omise si N=0 / non applicable — voir le template complet
> dans `chorus-feed.md` Phase 6.5 Step 3.

### Exemple concret (sandbox de référence : `08-ANSSI-PG-083-CENTRIC`)

```org
** ✅ Integrated — crypto-alea, ANSSI-PG-083 (7 règles / 0 table)
   Corpus : corpus/001-anssi-guide-mecanismes-crypto-3.00-2-vision.md
   | Section / Règle corpus                                    | Règles générées                     |
   |-----------------------------------------------------------+-------------------------------------|
   | §2.3.1 RègleArchiGénAléa.2, .3, .4                        | R01-check-archi-conformite.yml      |
   | §2.3.2 RègleGénPhysAléa.1, .2                             | R05-check-gen-phys-conformite.yml   |

** ⏭ Deferred — crypto-alea, ANSSI-PG-083 (2 sous-règles)
   | Section / Règle corpus                              | Raison                                                   |
   |-----------------------------------------------------+----------------------------------------------------------|
   | §2.3.1 RègleArchiGénAléa.1 (état interne)           | Non vérifiable par slot — attestée par existence Frame   |

** ⛔ Out of scope — ANSSI-PG-083 (sections SHARED, non génératrices)
   | Section                          | Raison           |
   |----------------------------------+------------------|
   | §1 Introduction (PG-083)         | SHARED — contexte|
```

### Anti-patterns à éviter (invisibles dans la webapp)

> Le premier anti-pattern (prose `* Coverage — agent`) est déjà illustré dans
> `chorus-feed.md` Phase 6.5 Step 3 § INCORRECT/CORRECT. Les deux cas spécifiques
> au `— label` manquant sont documentés ici car ils sont plus subtils :

```org
❌  ** ✅ Integrated
      agent-building (Mode A, 2026-10-29)   ← pas de "— label" sur la ligne **

❌  ** ✅ Integrated (5 rules / 4 helpers)   ← parenthèse sans "— label" avant
      Corpus : corpus/004-...
      | Section | Artefact |
```

---

## T7 — Classification à cinq niveaux (`chorus-complete-report`)

> Référence normative pour `chorus-complete-report` Phase C1.5 (reclassification
> de tous les éléments) et Phase C4 Step 3 (régénération du tableau Synthèse).
> Remplace le couple initial `📋`/`❓` produit par `chorus-check --explain`
> par un système à cinq niveaux reflétant fidèlement la certitude du verdict.

### Table des classes

| Classe | Nom | Critère |
|---|---|---|
| 📋 | Non-conformité certaine | `NON_CONFORME` · aucun slot inféré ni hypothèse par défaut |
| ✅ | Conformité certaine | `CONFORME` · aucun slot inféré ni hypothèse |
| ⚠️ | Verdict certain sous hypothèse | Verdict établi, mais ≥ 1 slot inféré, patché (`_patch_source`) ou renseigné par défaut non vérifié |
| ❓ | Verdict incertain | `_a_confirmer: 1` **ou** ambiguïté de `type_element` **ou** `(unprocessed)` avec `_rule_trace`/`motif` partiel |
| ⛔ | Non traité | `(unprocessed)` **et** aucun `_rule_trace` **et** aucun `motif` — Frame jamais atteinte par le pipeline |

### Mapping `_a_confirmer` → classe

- `_a_confirmer: 1` **et** ≥ 1 slot décisionnel absent → **❓**
- `_a_confirmer: 1` **et** tous les slots présents **et** ≥ 1 inféré/patché → **⚠️**

### Notation verdict+classe dans le tableau de synthèse

Le tableau de synthèse affiche le verdict courant **en plus** de la classe,
séparés par une espace : `CONFORME ✅`, `CONFORME ❓`, `NON_CONFORME 📋`,
`NON_CONFORME ⚠️`, `(unprocessed) ⛔`.

> Cette notation distingue au premier regard l'incertitude sur un résultat
> favorable (`CONFORME ❓`) de celle sur un résultat défavorable
> (`NON_CONFORME ⚠️`) sans lire les fiches de détail.

### Algorithme de reclassification (Phase C1.5 de `chorus-complete-report`)

Pour chaque élément `$e` du project JSON (tous les éléments, pas seulement les ❓) :

```
stat         = $e.statut_conformite   // '(unprocessed)'
has_trace    = ($e._rule_trace is non-empty array)
has_motif    = ($e.motif is defined)
a_confirmer  = ($e._a_confirmer == 1)
has_inferred = ($e._note =~ /hypothèse|inféré|default|patch/i)   # heuristique
```

Règles d'attribution (premières applicables, dans l'ordre) :

| Condition | Classe |
|---|---|
| `stat == '(unprocessed)'` **et** NOT `has_trace` **et** NOT `has_motif` | **⛔** |
| `stat == '(unprocessed)'` **et** (`has_trace` **ou** `has_motif`) | **❓** |
| `a_confirmer` **et** ≥ 1 slot décisionnel absent | **❓** |
| `a_confirmer` **et** tous slots présents **et** `has_inferred` | **⚠️** |
| `stat == 'NON_CONFORME'` **et** `has_inferred` | **📋** si verdict non affecté par l'hypothèse · **⚠️** sinon |
| `stat == 'NON_CONFORME'` **et** NOT `has_inferred` | **📋** |
| `stat == 'CONFORME'` **et** `has_inferred` | **⚠️** |
| `stat == 'CONFORME'` **et** NOT `has_inferred` | **✅** |

> `has_inferred` est une heuristique sur le champ `_note` — affiner par sandbox
> si les notes utilisent d'autres marqueurs (ex. `assumed`, `par défaut`,
> `structurellement absent`). Ne pas durcir au point de produire des faux positifs.

### Colonnes du tableau de synthèse (Phase C4 Step 3)

Colonnes **toujours présentes** :

| Colonne | Contenu |
|---|---|
| Élément | `id` du project JSON |
| Classe | emoji 5 niveaux (mis à jour après cross-check) |
| Verdict | `"stat classe"` ex. `CONFORME ✅`, `NON_CONFORME 📋` |
| Motif court | depuis `motif` ou dernière entrée `_rule_trace` |
| Action recommandée | `Corriger le produit` / `Valider avec l'ingénieur` / `Compléter les données` |

Colonnes **conditionnelles** (C9) — présentes uniquement si `index.org` déclare
un champ `chemin_par_defaut` ou `impact_path` sur les types d'éléments :

| Colonne | Contenu | Valeurs |
|---|---|---|
| Chemin | usage de l'élément dans le produit | `par défaut` / `option` / `non déterminé` |
| Bloquant | NON_CONFORME sur chemin par défaut | `oui` / `non` / `—` |

> **Règle :** si `index.org` ne déclare pas ces champs → colonnes absentes du tableau,
> jamais vides. La valeur `non déterminé` n'est utilisée que quand le champ est déclaré
> mais la source ne précise pas l'usage — jamais par défaut sans déclaration explicite.

### Compteurs du rapport (Phase C4 Step 3)

Recalculer mécaniquement depuis le tableau de synthèse finalisé :

```
n_p = count(📋)   n_v = count(✅)   n_w = count(⚠️)   n_q = count(❓)   n_u = count(⛔)
N   = n_p + n_v + n_w + n_q + n_u
```

Ligne `Éléments expliqués` :
```
Éléments expliqués : N (📋 n_p · ✅ n_v · ⚠️ n_w · ❓ n_q · ⛔ n_u)
```

Ligne `Pipeline` :
- `n_u == 0` → `Pipeline : SOLVED ✅`
- `n_u > 0`  → `Pipeline : SOLVED — n_u élément(s) non traité(s)`

Ligne `Bilan` :
```
N_nc non-conformité(s) sur M éléments (<X>%) — K élément(s) à confirmer ou non traités.
```
où `N_nc = n_p + n_w(NON_CONFORME)`, `K = n_q + n_u`.

---

## T8 — Structure à deux niveaux (`chorus-complete-report` Phase C4 Step 3)

> Gabarit de restructuration d'un `explain-*.md` appliqué par `chorus-complete-report`
> après toutes les vérifications croisées. Remplace la structure initiale de
> `chorus-check --explain` (fiches détaillées d'abord, Synthèse à la fin) par
> une structure orientée décideur : niveau 1 lisible en une page, niveau 2 en annexe.

### Niveau 1 — En-tête (≤ 1 page hors tableau)

```markdown
# <titre du rapport>
Date : <YYYY-MM-DD>
Pipeline : <SOLVED ✅ | SOLVED — N élément(s) non traité(s) | FAILED ❌>
Éléments expliqués : N (📋 n_p · ✅ n_v · ⚠️ n_w · ❓ n_q · ⛔ n_u)

---

## Cadrage

**Corpus utilisés :**

| # | Fichier | Agents | Version / Date |
|---|---|---|---|
| <NNN> | <fichier> | <agents> | <version ou date corpus> |

**Régime réglementaire KB :** <valeur depuis index.org, si déclarée — sinon omettre>
**Régime projet déclaré :** <valeur depuis project JSON `regime_reglementaire`, si présente — sinon omettre>
<si les deux sont présents et différents:>
> ⚠️ **Écart de régime détecté** — les verdicts ci-dessous sont produits par analogie
> entre le régime KB (<KB>) et le régime projet (<projet>). Chaque verdict concerné
> est marqué « par analogie » dans le tableau de synthèse.

**Périmètre couvert :** <types d'éléments pour lesquels au moins une règle existe>
**Périmètre non couvert :** <types présents dans le project JSON sans règle applicable — → ⛔>
**Éléments inférés par analogie :** <N, ou "aucun" si 0>

---

## 📚 KB & Project

<bloc canonique Phase E0.c — inchangé>

---

## Synthèse

<tableau Synthèse 5 niveaux — généré par T7, Phase C4 Step 3>

**Bilan :** <ligne Bilan T7>

**Points de décision :**
<liste numérotée des ❓ et ⚠️ bloquants — un point par ligne, format :>
<N>. `<id>` — <motif court> → <si X = A : verdict V1 ; si X = B : verdict V2>

---
```

> Le niveau 1 ne contient aucun paragraphe « Pourquoi cette règle s'applique »,
> aucune table `_rule_trace`, aucun bloc de vérification croisée.
> Un décideur lit le niveau 1 seul et sait quels points bloquent.

### Niveau 2 — Annexe (fiches détaillées)

```markdown
---

## Annexe — Détail par élément

> Les blocs suivants sont produits par `chorus-check --explain` et enrichis par
> `chorus-complete-report`. Chaque fiche contient : verdict, règle, valeurs lues,
> chaîne de règles (`_rule_trace`), et vérification croisée source (si applicable).

<fiches détaillées dans l'ordre du project JSON — une par élément de TARGETS>
```

> Les fiches dont l'incertitude est identique à une autre sont regroupées
> (C11b) : une fiche mutualisée avec la liste des éléments concernés.

### Gabarit section « Décisions terminologiques » (C4b)

> Inclure cette section si `thesaurus-log-<project-slug>.md` existe
> **ou** si des décisions ont été enregistrées dans `agent/thesaurus/*.org`
> depuis le dernier import. Inclure vide (sans entrées) si aucune décision
> mais que le rapport est enrichi par `chorus-complete-report` — jamais
> absente après ce skill.

```markdown
---

## Décisions terminologiques

> Termes validés ou rejetés depuis chorus-web ou lors de l'import.
> Déjà intégrés dans `agent/thesaurus/<shard>.org`.

| Date | Terme | Action | type_element | slot | Valeur | Shard | Source import |
|---|---|---|---|---|---|---|---|
| <YYYY-MM-DD> | `<terme>` | ✅ confirmé / ❌ rejeté | <type> | <slot> | <val> | <shard> | <import-report> |

📒 Journal complet : `thesaurus-log-<project-slug>.md`
```

> Si aucune décision : remplacer le tableau par `*(aucune décision terminologique enregistrée)*`.

### Règle de restructuration (Phase C4 Step 3)

Lorsque `chorus-complete-report` applique T8 sur un `explain-*.md` existant :

1. **Extraire** tous les blocs `### <id> — <type_element>` (fiches détaillées).
2. **Conserver intact** le bloc `## 📚 KB & Project`.
3. **Générer le niveau 1** : titre + statut + Cadrage + KB&Project + Synthèse T7 + Bilan + Points de décision.
4. **Assembler le niveau 2** : `## Annexe — Détail par élément` + fiches extraites (avec cross-checks déjà patché en Phase C4 Steps 1–2).
5. **Ajouter la section Décisions terminologiques** après l'Annexe.
6. **Réécrire le fichier** (après backup — déjà effectué en Phase C4 "Before any write").

> ⚠️ La restructuration remplace l'intégralité du fichier. Ne l'appliquer
> qu'après que toutes les vérifications croisées (Phase C4 Steps 1–2) sont
> complètes — jamais à mi-chemin.

---

## T9 — Synthèse par groupe (C10)

> Ajoutée par `chorus-complete-report` Phase C4 Step 3 après le tableau Synthèse T7,
> uniquement si `index.org` du sandbox déclare des groupes de types
> (section `** Groupes`, `** Families`, `** Categories`, ou équivalent).
> **Absente si aucun groupe n'est déclaré** — ne jamais générer de section vide.

### Lecture des groupes depuis `index.org` (Phase C0.5)

```
groups = []
Pour chaque entrée de type groupe dans $SANDBOX/agent/chorus/index.org :
  groups.append({
    name:  <nom du groupe tel que déclaré>,
    types: [<type_element_1>, <type_element_2>, ...]
  })
```

Si `groups` est vide → section absente. Les noms et membres des groupes
viennent exclusivement de `index.org` — jamais hardcodés dans le skill.

### Gabarit

```markdown
---

## Synthèse par groupe

<répéter pour chaque groupe de `groups` :>

### <Nom du groupe>

| Élément | Classe | Verdict | Motif court |
|---|---|---|---|
| <id> | 📋/✅/⚠️/❓/⛔ | <stat> <classe> | <motif court> |

**Groupe :** <n_nc> non-conformité(s) sur <n_total> éléments (<X>%)
```

---

## T10 — Gabarit « Pourquoi cette règle s'applique » (C11)

> Remplace la prose libre du bloc `**Pourquoi cette règle s'applique :**`
> de `chorus-check` Phase E3 par un gabarit structuré à 3 champs.
> Réduit la verbosité et élimine les répétitions entre éléments similaires.

### Template (FR)

```markdown
**Pourquoi cette règle s'applique :**
- **Règle :** `<rule_id>` — <description d'une ligne issue du commentaire YAML ou de la KB org>
- **Condition déclenchante :** `<FIND.attribut> = <FIND.filtre>` — <pourquoi ce filtre est satisfait par cet élément>
- **Résultat :** <ce que la règle a publié ou conclu, en une phrase>
```

### Template (EN)

```markdown
**Why this rule applies:**
- **Rule:** `<rule_id>` — <one-line description from YAML comment or KB org>
- **Triggering condition:** `<FIND.attribut> = <FIND.filtre>` — <why this filter matches this element>
- **Outcome:** <what the rule published or concluded, in one sentence>
```

> **Règle de remplissage :**
> - `rule_id` : dernière entrée de `_rule_trace` dont le `corpus_ref` n'est pas un agrégateur
> - `FIND.attribut`/`FIND.filtre` : lus depuis le fichier YAML de la règle
> - `Résultat` : valeur publiée sur le slot de verdict (ex. `conforme = NON_CONFORME`)
>
> **Ne jamais remplacer ce gabarit par de la prose libre** — la structure fixe permet
> à `chorus-complete-report` de détecter et dédoublonner les fiches dont la condition
> déclenchante et le résultat sont identiques (C11b).
