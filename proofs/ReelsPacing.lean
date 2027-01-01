/-! Model of the pacing and queue in `State`, `wait_needed` and `run`, reels.py.
Whole seconds, newest ask first. `recent ++ old` is every ask that ever happened; the code itself remembers only
`recent.take 20`, and losing its record moves everything to `old`. Assumed, not proven: the clock counts real
seconds (a computer clock set forwards can cut a limit short; set back, the tool only waits longer), a lost record
is noticed (`used` marker, tested), one run at a time holds the lock, and one ask is one Reel (yt-dlp makes several
web requests for it). A run that dies while asking counts as refused when it asked.
A link refused 3 times is set aside: it leaves `queue` for `done`, which holds every link that is finished with, saved
or not (`saved` also stands for an answer that left no usable file). `strikes` has a link once for each refusal the
record remembers. Here a lost record keeps the queue; in the real tool the queue is in the lost file and goes with it. -/

inductive Answer | saved | unanswered | refused (after : Nat) | died

inductive Event
  | attempt (a : Answer)
  | lost

structure S where
  clock : Nat
  recent : List Nat
  old : List Nat
  refused : Option Nat
  refusals : List Nat      -- every real refusal, for the promise only
  queue : List Nat
  done : List Nat
  strikes : List Nat

def start (q : List Nat) : S := ⟨0, [], [], none, [], q, [], []⟩

/-- Refusals of one link before it is set aside: `STRIKES`. -/
def maxStrikes : Nat := 3

/-- `wait_needed` is zero. -/
def mayAsk (now : Nat) (asked : List Nat) (refused : Option Nat) : Bool :=
  (match asked[0]? with | none => true | some l => decide (l + 60 ≤ now)) &&
  (match asked[19]? with | none => true | some l => decide (l + 86400 ≤ now)) &&
  (match refused with | none => true | some r => decide (r + 86400 ≤ now))

/-- `wait` seconds pass, then something happens. -/
def step (s : S) (e : Nat × Event) : S :=
  let now := s.clock + e.1
  match e.2, s.queue with
  | .lost, _ => { s with clock := now, recent := [], old := s.recent ++ s.old, refused := some now, strikes := [] }
  | .attempt _, [] => { s with clock := now }
  | .attempt a, c :: rest =>
    if mayAsk now (s.recent.take 20) s.refused then
      match a with
      | .saved => { s with clock := now, recent := now :: s.recent, refused := none, queue := rest, done := c :: s.done }
      | .unanswered => { s with clock := now, recent := now :: s.recent, refused := none }
      | .refused d => { s with clock := now + d, recent := now :: s.recent, refused := some (now + d),
                               refusals := (now + d) :: s.refusals, strikes := c :: s.strikes,
                               queue := if maxStrikes ≤ s.strikes.count c + 1 then rest else rest ++ [c],
                               done := if maxStrikes ≤ s.strikes.count c + 1 then c :: s.done else s.done }
      | .died => { s with clock := now, recent := now :: s.recent, refused := some now, refusals := now :: s.refusals }
    else { s with clock := now }

/-- Asks `k` apart in the list are at least `g` seconds apart. -/
def Apart (k g : Nat) (l : List Nat) : Prop :=
  ∀ i a b, l[i]? = some a → l[i + k]? = some b → b + g ≤ a

theorem apart_cons {k g n : Nat} {l : List Nat} (h : Apart (k+1) g l)
    (hn : ∀ b, l[k]? = some b → b + g ≤ n) : Apart (k+1) g (n :: l) := by
  intro i a b ha hb
  cases i with
  | zero =>
    simp at ha
    have : (n :: l)[k+1]? = l[k]? := by simp
    rw [Nat.zero_add, this] at hb
    exact ha ▸ hn b hb
  | succ i =>
    have e : i + 1 + (k + 1) = (i + (k + 1)) + 1 := by omega
    rw [e] at hb
    simp only [List.getElem?_cons_succ] at ha hb
    exact h i a b ha hb

/-- The three promises, on every ask that ever happened. -/
def Kept (s : S) : Prop :=
  Apart 1 60 (s.recent ++ s.old) ∧ Apart 20 86400 (s.recent ++ s.old) ∧
  ∀ r ∈ s.refusals, ∀ a ∈ s.recent ++ s.old, a ≤ r ∨ r + 86400 ≤ a

structure Safe (s : S) : Prop where
  kept : Kept s
  past : ∀ a ∈ s.recent ++ s.old, a ≤ s.clock
  pastR : ∀ r ∈ s.refusals, r ≤ s.clock
  far : ∀ a ∈ s.recent, ∀ b ∈ s.old, b + 86400 ≤ a
  bridge : s.recent = [] → s.old = [] ∨ ∃ r, s.refused = some r ∧ ∀ b ∈ s.old, b ≤ r
  quiet : ∀ r ∈ s.refusals, (∃ q, s.refused = some q ∧ r ≤ q) ∨ ∃ a ∈ s.recent ++ s.old, r + 86400 ≤ a

theorem waited {s : S} (h : Safe s) {now : Nat} (later : s.clock ≤ now)
    (ok : mayAsk now (s.recent.take 20) s.refused = true) :
    (∀ b, (s.recent ++ s.old)[0]? = some b → b + 60 ≤ now) ∧
    (∀ b, (s.recent ++ s.old)[19]? = some b → b + 86400 ≤ now) ∧
    (∀ b ∈ s.old, b + 86400 ≤ now) ∧ (∀ r ∈ s.refusals, r + 86400 ≤ now) := by
  simp only [mayAsk, Bool.and_eq_true] at ok
  obtain ⟨⟨o1, o2⟩, o3⟩ := ok
  have old : ∀ b ∈ s.old, b + 86400 ≤ now := by
    intro b hb
    cases hr : s.recent with
    | nil =>
      rcases h.bridge hr with e | ⟨r, e, k⟩
      · simp [e] at hb
      · rw [e] at o3; have := k b hb; simp at o3; omega
    | cons a t =>
      have := h.far a (by simp [hr]) b hb
      have := h.past a (by simp [hr]); omega
  refine ⟨?_, ?_, old, ?_⟩
  · intro b hb
    by_cases l : 0 < s.recent.length
    · rw [List.getElem?_append_left l] at hb
      rw [List.getElem?_take_of_lt (by omega), hb] at o1; simpa using o1
    · rw [List.getElem?_append_right (by omega)] at hb
      have := old b (List.mem_of_getElem? hb); omega
  · intro b hb
    by_cases l : 19 < s.recent.length
    · rw [List.getElem?_append_left l] at hb
      rw [List.getElem?_take_of_lt (by omega), hb] at o2; simpa using o2
    · rw [List.getElem?_append_right (by omega)] at hb
      exact old b (List.mem_of_getElem? hb)
  · intro r hr
    rcases h.quiet r hr with ⟨q, e, k⟩ | ⟨a, ha, k⟩
    · rw [e] at o3; simp at o3; omega
    · have := h.past a ha; omega

/-- One allowed ask at `now`, whatever the answer. -/
theorem ask_ok {s t : S} (h : Safe s) {now : Nat} (later : s.clock ≤ now)
    (ok : mayAsk now (s.recent.take 20) s.refused = true)
    (e1 : t.recent = now :: s.recent) (e2 : t.old = s.old) (e3 : now ≤ t.clock)
    (e4 : t.refusals = s.refusals ∨ ∃ r, now ≤ r ∧ r ≤ t.clock ∧ t.refused = some r ∧ t.refusals = r :: s.refusals) :
    Safe t := by
  obtain ⟨w1, w2, w3, w4⟩ := waited h later ok
  have old : ∀ r ∈ s.refusals, r ∈ s.refusals ∧ r + 86400 ≤ now := fun r hr => ⟨hr, w4 r hr⟩
  have split : ∀ r ∈ t.refusals, r ∈ s.refusals ∨ (now ≤ r ∧ r ≤ t.clock ∧ t.refused = some r) := by
    intro r hr
    rcases e4 with e | ⟨q, a, b, c, d⟩
    · exact .inl (e ▸ hr)
    · rw [d] at hr
      rcases List.mem_cons.1 hr with rfl | hr
      · exact .inr ⟨a, b, c⟩
      · exact .inl hr
  have all : t.recent ++ t.old = now :: (s.recent ++ s.old) := by simp [e1, e2]
  constructor
  · refine ⟨?_, ?_, ?_⟩
    · rw [all]; exact apart_cons h.kept.1 w1
    · rw [all]; exact apart_cons h.kept.2.1 w2
    · rw [all]; intro r hr a ha
      rcases split r hr with hr | ⟨x, _, _⟩ <;> rcases List.mem_cons.1 ha with rfl | ha
      · exact .inr (w4 r hr)
      · exact h.kept.2.2 r hr a ha
      · exact .inl x
      · have := h.past a ha; exact .inl (by omega)
  · rw [all]; intro a ha
    rcases List.mem_cons.1 ha with rfl | ha
    · exact e3
    · have := h.past a ha; omega
  · intro r hr
    rcases split r hr with hr | ⟨_, x, _⟩
    · have := h.pastR r hr; omega
    · exact x
  · rw [e1, e2]; intro a ha b hb
    rcases List.mem_cons.1 ha with rfl | ha
    · exact w3 b hb
    · exact h.far a ha b hb
  · intro e; simp [e1] at e
  · rw [all]; intro r hr
    rcases split r hr with hr | ⟨_, _, x⟩
    · exact .inr ⟨now, by simp, w4 r hr⟩
    · exact .inl ⟨r, x, Nat.le_refl r⟩

theorem wait_ok {s : S} (h : Safe s) (d : Nat) : Safe { s with clock := s.clock + d } :=
  ⟨h.kept, fun a ha => Nat.le_trans (h.past a ha) (Nat.le_add_right ..),
   fun r hr => Nat.le_trans (h.pastR r hr) (Nat.le_add_right ..), h.far, h.bridge, h.quiet⟩

theorem step_ok (s : S) (e) (h : Safe s) : Safe (step s e) := by
  obtain ⟨d, ev⟩ := e
  have l : s.clock ≤ s.clock + d := Nat.le_add_right ..
  cases ev with
  | lost =>
    refine ⟨?_, ?_, ?_, ?_, ?_, ?_⟩ <;> simp only [step, Kept, List.nil_append]
    · exact h.kept
    · intro a ha; exact Nat.le_trans (h.past a ha) l
    · intro r hr; exact Nat.le_trans (h.pastR r hr) l
    · intro a ha; simp at ha
    · intro _; exact .inr ⟨_, rfl, fun b hb => Nat.le_trans (h.past b hb) l⟩
    · intro r hr; exact .inl ⟨_, rfl, Nat.le_trans (h.pastR r hr) l⟩
  | attempt a =>
    unfold step
    cases hq : s.queue with
    | nil => simpa [hq] using wait_ok h d
    | cons c rest =>
      simp only
      split
      · rename_i ok
        cases a with
        | saved => exact ask_ok h l ok rfl rfl (Nat.le_refl _) (.inl rfl)
        | unanswered => exact ask_ok h l ok rfl rfl (Nat.le_refl _) (.inl rfl)
        | refused w =>
          exact ask_ok h l ok rfl rfl (Nat.le_add_right ..)
            (.inr ⟨_, Nat.le_add_right .., Nat.le_refl _, rfl, rfl⟩)
        | died => exact ask_ok h l ok rfl rfl (Nat.le_refl _) (.inr ⟨_, Nat.le_refl _, Nat.le_refl _, rfl, rfl⟩)
      · exact hq ▸ wait_ok h d

theorem all_ok (es : List (Nat × Event)) : ∀ s, Safe s → Safe (es.foldl step s) := by
  induction es with
  | nil => intro s h; exact h
  | cons e t ih => intro s h; exact ih _ (step_ok s e h)

/-- No sequence of waits, answers, refusals, dying runs, restarts and lost records breaks a promise: every two asks
are 60 seconds apart, the 21st comes at least 24 hours after the 1st, and none falls in the 24 hours after a refusal. -/
theorem no_way_around (q : List Nat) (es : List (Nat × Event)) : Kept (es.foldl step (start q)) := by
  refine (all_ok es (start q) ?_).kept
  constructor <;> simp [start, Kept, Apart]

/-- No Reel is lost or repeated: those waiting and those finished are always exactly those queued. -/
theorem none_lost (es : List (Nat × Event)) : ∀ s : S,
    ((es.foldl step s).queue ++ (es.foldl step s).done).Perm (s.queue ++ s.done) := by
  induction es with
  | nil => intro s; exact .refl _
  | cons e t ih =>
    intro s
    refine (ih (step s e)).trans ?_
    obtain ⟨d, ev⟩ := e
    unfold step
    cases ev with
    | lost => exact .refl _
    | attempt a =>
      cases hq : s.queue with
      | nil => simp
      | cons c rest =>
        simp only
        split
        · cases a
          · exact List.perm_middle
          · simp
          · simp only; split
            · exact List.perm_middle
            · simp only [List.append_assoc]; exact List.perm_middle
          · simp
        · simp

/-- What keeps a dead link from being asked for again and again. -/
structure Fair (s : S) : Prop where
  nodup : s.queue.Nodup
  waiting : ∀ c ∈ s.queue, s.strikes.count c < maxStrikes
  ever : ∀ c, s.strikes.count c ≤ maxStrikes

theorem fair_step (s : S) (e) (h : Fair s) : Fair (step s e) := by
  obtain ⟨d, ev⟩ := e
  cases ev with
  | lost => exact ⟨h.nodup, by simp [step, maxStrikes], by simp [step]⟩
  | attempt a =>
    unfold step
    cases hq : s.queue with
    | nil => exact ⟨by simp, by simp, h.ever⟩
    | cons c rest =>
      have nd := h.nodup; rw [hq] at nd
      have hc : c ∉ rest := (List.nodup_cons.1 nd).1
      have hr : rest.Nodup := (List.nodup_cons.1 nd).2
      have wc : s.strikes.count c < maxStrikes := h.waiting c (by simp [hq])
      have wr : ∀ x ∈ rest, s.strikes.count x < maxStrikes := fun x hx => h.waiting x (by simp [hq, hx])
      simp only
      split
      · cases a with
        | saved => exact ⟨hr, wr, h.ever⟩
        | unanswered => exact ⟨nd, fun x hx => h.waiting x (hq ▸ hx), h.ever⟩
        | died => exact ⟨nd, fun x hx => h.waiting x (hq ▸ hx), h.ever⟩
        | refused w =>
          have other : ∀ x ∈ rest, (c :: s.strikes).count x = s.strikes.count x := by
            intro x hx
            have : c ≠ x := fun e => hc (e ▸ hx)
            simp [this]
          refine ⟨?_, ?_, ?_⟩
          · simp only; split
            · exact hr
            · rw [List.nodup_append]
              refine ⟨hr, by simp, ?_⟩
              intro a ha b hb e
              have : b = c := by simpa using hb
              rw [this] at e; rw [e] at ha; exact hc ha
          · simp only; intro x hx
            split at hx
            · rw [other x hx]; exact wr x hx
            · rcases List.mem_append.1 hx with hx | hx
              · rw [other x hx]; exact wr x hx
              · have : x = c := by simpa using hx
                subst this; simp only [List.count_cons_self]; omega
          · intro x
            by_cases e : c = x
            · subst e; simp only [List.count_cons_self]; omega
            · simp only [List.count_cons, beq_iff_eq, e, if_false]; exact h.ever x
      · exact ⟨nd, fun x hx => h.waiting x (hq ▸ hx), h.ever⟩

/-- One dead link cannot be asked for without end: between two losses of the record no link is refused more than
3 times, and one that has been refused 3 times is no longer queued. (Links queued once each, as `add` keeps them.) -/
theorem dead_link_set_aside (q : List Nat) (nd : q.Nodup) (es : List (Nat × Event)) :
    (∀ c, (es.foldl step (start q)).strikes.count c ≤ 3) ∧
    ∀ c ∈ (es.foldl step (start q)).queue, (es.foldl step (start q)).strikes.count c < 3 := by
  have all : ∀ (es : List (Nat × Event)) s, Fair s → Fair (es.foldl step s) := by
    intro es
    induction es with
    | nil => intro s h; exact h
    | cons e t ih => intro s h; exact ih _ (fair_step s e h)
  have f := all es (start q) ⟨nd, by simp [start, maxStrikes], by simp [start]⟩
  exact ⟨f.ever, f.waiting⟩

#print axioms no_way_around
#print axioms none_lost
#print axioms dead_link_set_aside

def show' (s : S) : String :=
  s!"= {(s.recent.take 20).reverse} {match s.refused with | none => "-" | some r => toString r} {s.queue} {s.queue.map s.strikes.count}"

/-- First line: how many Reels are queued (0, 1, 2...). Then one event a line: seconds waited, then s, u, d, l or r SECONDS. -/
def main : IO Unit := do
  let lines := ((← (← IO.getStdin).readToEnd).splitOn "\n").filter (· ≠ "")
  let mut s := start (List.range (lines.head!.toNat!))
  for l in lines.tail! do
    let w := l.splitOn " "
    let ev := match w[1]! with
      | "s" => Event.attempt .saved | "u" => .attempt .unanswered | "d" => .attempt .died
      | "r" => .attempt (.refused w[2]!.toNat!) | _ => .lost
    s := step s (w[0]!.toNat!, ev)
    IO.println (show' s)
