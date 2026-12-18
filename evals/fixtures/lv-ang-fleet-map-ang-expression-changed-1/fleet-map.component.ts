import { AfterViewInit, Component, ElementRef, NgZone, OnDestroy, OnInit } from "@angular/core";
import { Subject, Subscription, switchMap, takeUntil } from "rxjs";
import { FleetService, MapHandle, MapLibrary, Vehicle } from "./fleet.service";

/** Fleet map: live vehicle positions on a map that renders outside Angular for speed. */
@Component({
  selector: "app-fleet-map",
  template: `
    <div class="map"></div>
    <p>{{ vehicles.length }} vehicles, zoom {{ zoomLevel }}, {{ fps }} fps, tiles {{ tileStatus }}</p>
    <p>{{ vehicleCount }} on screen, cache {{ cacheReady ? "ready" : "cold" }}</p>
    <p *ngIf="selected">Selected {{ selected.plate }}: {{ details?.driver }}</p>
    <p *ngIf="address">Last search: {{ address }}</p>
  `,
})
export class FleetMapComponent implements OnInit, AfterViewInit, OnDestroy {
  vehicles: Vehicle[] = [];
  selected: Vehicle | null = null;
  details: { driver: string } | null = null;
  zoomLevel = 12;
  fps = 0;
  tileStatus = "idle";
  vehicleCount = 0;
  cacheReady = false;
  address = "";
  private frames = 0;
  private frameId = 0;
  private map?: MapHandle;
  private routeSub?: Subscription;
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly zone: NgZone,
    private readonly fleet: FleetService,
    private readonly mapLib: MapLibrary,
    private readonly host: ElementRef<HTMLElement>,
  ) {}

  ngOnInit(): void {
    this.fleet.vehicles$.pipe(takeUntil(this.destroy$)).subscribe((vehicles) => {
      this.vehicles = vehicles;
    });
    this.fleet.zoom$.pipe(takeUntil(this.destroy$)).subscribe((zoom) => {
      this.map?.setZoom(zoom);
    });
    this.fleet.selection$
      .pipe(
        switchMap((id) => this.fleet.details(id)),
        takeUntil(this.destroy$),
      )
      .subscribe((details) => {
        this.details = details;
      });
    this.routeSub = this.fleet.route$.subscribe((route) => {
      this.map?.drawRoute(route);
    });
  }

  ngAfterViewInit(): void {
    this.zone.runOutsideAngular(() => {
      this.map = this.mapLib.create(this.host.nativeElement.querySelector(".map") as HTMLElement);
      this.map.on("moveend", () => {
        this.zone.run(() => {
          this.zoomLevel = this.map!.getZoom();
        });
      });
      this.map.on("tileload", () => {
        this.zone.run(() => {
          this.tileStatus = "loaded";
        });
      });
      const loop = () => {
        this.frames += 1;
        this.frameId = requestAnimationFrame(loop);
      };
      this.frameId = requestAnimationFrame(loop);
      const meter = setInterval(() => {
        this.zone.run(() => {
          this.fps = this.frames;
        });
        this.frames = 0;
      }, 1000);
      this.destroy$.subscribe(() => clearInterval(meter));
      const request = indexedDB.open("fleet-cache");
      request.onsuccess = () => {
        this.zone.run(() => {
          this.cacheReady = true;
        });
      };
    });
    this.host.nativeElement.classList.add("ready");
    this.vehicleCount = this.vehicles.length;
  }

  search(address: string): void {
    this.mapLib.geocode(address, (result) => {
      this.zone.run(() => {
        this.address = result.label;
      });
    });
  }

  select(vehicle: Vehicle): void {
    this.selected = vehicle;
    this.fleet.select(vehicle.id);
  }

  ngOnDestroy(): void {
    cancelAnimationFrame(this.frameId);
    this.destroy$.next();
    this.destroy$.complete();
    this.routeSub?.unsubscribe();
    this.map?.remove();
  }
}
