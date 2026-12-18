import { ChangeDetectionStrategy, ChangeDetectorRef, Component, Input, OnDestroy, OnInit } from "@angular/core";
import { FormBuilder, Validators } from "@angular/forms";
import { Subject, Subscription, debounceTime, switchMap, takeUntil } from "rxjs";
import { Profile, ProfileService } from "./profile.service";

/** Profile form: reactive fields with a live username check, an autosaved draft and a skills list. */
@Component({
  selector: "app-profile-form",
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <form [formGroup]="form">
      <input formControlName="username" />
      <small *ngIf="usernameTaken">Taken</small>
      <input formControlName="email" />
      <textarea formControlName="bio"></textarea>
    </form>
    <p>{{ form.valid ? "valid" : "invalid" }}, saved {{ savedAt }}, {{ skills.length }} skills, {{ errors.length }} errors</p>
    <p>{{ dirtyFields }} changed, {{ completion }}% complete</p>
  `,
})
export class ProfileFormComponent implements OnInit, OnDestroy {
  @Input() profile!: Profile;
  readonly form = this.fb.nonNullable.group({
    username: ["", [Validators.required, Validators.minLength(3)]],
    email: ["", [Validators.required, Validators.email]],
    bio: [""],
  });
  usernameTaken = false;
  savedAt = "never";
  skills: string[] = [];
  errors: string[] = [];
  dirtyFields = 0;
  completion = 0;
  private draftSub?: Subscription;
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly fb: FormBuilder,
    private readonly profiles: ProfileService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    this.form.patchValue(this.profile);
    this.form.controls.username.valueChanges
      .pipe(
        debounceTime(300),
        switchMap((name) => this.profiles.isTaken(name)),
        takeUntil(this.destroy$),
      )
      .subscribe((nameTaken) => {
        this.usernameTaken = nameTaken;
        this.cdr.markForCheck();
      });
    this.form.statusChanges.pipe(takeUntil(this.destroy$)).subscribe(() => {
      this.completion = Math.round((Object.values(this.form.value).filter(Boolean).length / 3) * 100);
      this.cdr.markForCheck();
    });
    this.form.valueChanges.pipe(takeUntil(this.destroy$)).subscribe(() => {
      this.dirtyFields = Object.values(this.form.controls).filter((control) => control.dirty).length;
      this.cdr.markForCheck();
    });
    this.profiles.errors$.pipe(takeUntil(this.destroy$)).subscribe((message) => {
      this.errors = [...this.errors, message];
      this.cdr.markForCheck();
    });
    this.draftSub = this.form.valueChanges
      .pipe(
        debounceTime(2000),
        switchMap((draft) => this.profiles.saveDraft(draft)),
      )
      .subscribe((at) => {
        this.savedAt = at;
        this.cdr.markForCheck();
      });
  }

  addSkill(skill: string): void {
    this.skills = [...this.skills, skill];
    this.cdr.markForCheck();
  }

  removeSkill(skill: string): void {
    this.skills = this.skills.filter((s) => s !== skill);
    this.cdr.markForCheck();
  }

  clearErrors(): void {
    this.errors = [];
    this.cdr.markForCheck();
  }

  submit(): void {
    if (this.form.invalid) return;
    this.profiles.save(this.form.getRawValue()).subscribe(() => {
      this.form.markAsPristine();
      this.cdr.markForCheck();
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.draftSub?.unsubscribe();
  }
}
