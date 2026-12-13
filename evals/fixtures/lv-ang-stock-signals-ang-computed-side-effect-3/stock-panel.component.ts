import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  OnDestroy,
  computed,
  effect,
  inject,
  signal,
} from "@angular/core";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { Subscription } from "rxjs";
import { Product, StockService } from "./stock.service";

/** Warehouse stock panel: products with a reorder threshold, a low-stock alert and a sync indicator. */
@Component({
  selector: "app-stock-panel",
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>{{ summary() }}</h2>
    <p>{{ reorders() }} to reorder, {{ syncs() }} syncs, last sync {{ lastSync }}</p>
    <p>{{ visible }} visible, {{ notes.length }} notes</p>
    <ul>
      <li *ngFor="let product of products()">{{ product.sku }}: {{ product.onHand }}</li>
    </ul>
  `,
})
export class StockPanelComponent implements AfterViewInit, OnDestroy {
  private readonly stock = inject(StockService);
  private readonly cdr = inject(ChangeDetectorRef);
  readonly products = signal<Product[]>([]);
  readonly threshold = signal(10);
  readonly syncs = signal(0);
  readonly reorders = signal(0);
  readonly filters = signal({ category: "all", onlyLow: false });
  readonly trail = signal<string[]>([]);
  lastSync = new Date(0).toISOString();
  visible = 0;
  notes: string[] = [];
  held: Record<string, number> = {};
  private feedSub: Subscription | undefined;

  readonly lowCount = computed(() => this.products().filter((p) => p.onHand < this.threshold()).length);
  readonly totalUnits = computed(() => this.products().reduce((sum, p) => sum + p.onHand, 0));
  readonly summary = computed(() => `${this.lowCount()} low of ${this.products().length}, ${this.totalUnits()} units`);
  readonly alert = computed(() => { document.body.classList.toggle("low-stock", this.lowCount() > 3); return this.lowCount() > 3; });

  constructor() {
    effect(
      () => {
        this.reorders.set(this.lowCount());
      },
      { allowSignalWrites: true },
    );
    effect(
      () => {
        this.products();
        this.syncs.update((n) => n + 1);
      },
      { allowSignalWrites: true },
    );
    effect(
      () => {
        this.trail.update((steps) => [...steps.slice(-19), this.summary()]);
      },
      { allowSignalWrites: true },
    );
    this.stock.products$.pipe(takeUntilDestroyed()).subscribe((products) => this.products.set(products));
    this.stock.thresholds$.pipe(takeUntilDestroyed()).subscribe((value) => this.threshold.set(value));
    this.feedSub = this.stock.feed$.subscribe((note) => {
      this.notes = [...this.notes, note];
      this.cdr.markForCheck();
    });
  }

  ngAfterViewInit(): void {
    this.cdr.markForCheck();
  }

  receive(sku: string, quantity: number): void {
    this.products.update((list) => list.map((p) => (p.sku === sku ? { ...p, onHand: p.onHand + quantity } : p)));
  }

  discontinue(sku: string): void {
    this.products.update((list) => list.filter((p) => p.sku !== sku));
  }

  hold(sku: string, quantity: number): void {
    this.held = { ...this.held, [sku]: quantity };
    this.cdr.markForCheck();
  }

  dismiss(note: string): void {
    this.notes = this.notes.filter((n) => n !== note);
    this.cdr.markForCheck();
  }

  setCategory(category: string): void {
    this.filters.update((current) => ({ ...current, category }));
  }

  ngOnDestroy(): void {
    this.feedSub?.unsubscribe();
  }
}
