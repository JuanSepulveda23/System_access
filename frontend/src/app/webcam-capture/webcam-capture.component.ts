// frontend/src/app/webcam-capture/webcam-capture.component.ts
import { Component, ElementRef, NgModule, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { fromEvent, interval, Subject } from 'rxjs';
import { filter, take, takeUntil } from 'rxjs/operators';
import { ApiService } from '../api.service';
import { RegisterDialogComponent } from '../register-dialog/register-dialog.component';
import { CommonModule } from '@angular/common';


@Component({
  selector: 'app-webcam-capture',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './webcam-capture.component.html',
  styleUrls: ['./webcam-capture.component.scss']
})
export class WebcamCaptureComponent implements OnInit, OnDestroy {
  @ViewChild('video') videoElement!: ElementRef<HTMLVideoElement>;
  @ViewChild('canvas') canvasElement!: ElementRef<HTMLCanvasElement>;

  private stream!: MediaStream;
  private destroy$ = new Subject<void>();
  private frames: Blob[] = [];
  isCapturing = false;
  isProcessing = false;
  previewImage: string | null = null;

  constructor(
    private apiService: ApiService,
    private snackBar: MatSnackBar,
    private dialog: MatDialog
  ) {}

  async ngOnInit() {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: true });
      this.videoElement.nativeElement.srcObject = this.stream;
    } catch (err) {
      this.showError('Error al acceder a la cámara: ' + err);
    }
  }

  ngOnDestroy() {
    this.destroy$.next();
    this.destroy$.complete();
    if (this.stream) {
      this.stream.getTracks().forEach(track => track.stop());
    }
  }

  startCapture(mode: 'identify' | 'register') {
    this.frames = [];
    this.isCapturing = true;
    this.previewImage = null;

    // Captura 30 frames en ~1.5 segundos (ráfaga rápida para liveness)
    interval(50).pipe(
      take(30),
      takeUntil(this.destroy$)
    ).subscribe({
      next: () => this.captureFrame(),
      complete: () => this.processCapture(mode)
    });
  }

  private captureFrame() {
    const video = this.videoElement.nativeElement;
    const canvas = this.canvasElement.nativeElement;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob(blob => {
      if (blob) {
        this.frames.push(blob);
        if (this.frames.length === 1) {
          // Preview del primer frame
          const reader = new FileReader();
          reader.onload = () => this.previewImage = reader.result as string;
          reader.readAsDataURL(blob);
        }
      }
    }, 'image/jpeg', 0.95);
  }

  private async processCapture(mode: 'identify' | 'register') {
    this.isCapturing = false;
    this.isProcessing = true;

    try {
      if (mode === 'identify') {
        const response = await this.apiService.identify(this.frames).toPromise();
        this.handleIdentifyResponse(response);
      } else {
        const dialogRef = this.dialog.open(RegisterDialogComponent);
        dialogRef.afterClosed().pipe(
          filter(data => !!data),
          take(1)
        ).subscribe(data => {
          this.apiService.register(data.name, data.age, this.frames).subscribe(
            res => this.handleRegisterResponse(res),
            err => this.showError('Error en registro: ' + err.message)
          );
        });
      }
    } catch (err) {
      this.showError('Error en procesamiento: ' + err);
    } finally {
      this.isProcessing = false;
    }
  }

  private handleIdentifyResponse(response: any) {
    if (response.ok && response.match) {
      this.snackBar.open(`Bienvenido, ${response.name}! (Score: ${response.score.toFixed(2)})`, 'OK', { duration: 5000, panelClass: ['success-snackbar'] });
    } else if (response.ok) {
      this.snackBar.open(`Usuario no reconocido (Score: ${response.score.toFixed(2)} < ${response.threshold})`, 'OK', { duration: 5000, panelClass: ['warning-snackbar'] });
    } else {
      this.showError(response.error);
    }
  }

  private handleRegisterResponse(response: any) {
    if (response.ok && response.registered) {
      this.snackBar.open(`Registro exitoso: ${response.name}, Edad: ${response.age}`, 'OK', { duration: 5000, panelClass: ['success-snackbar'] });
    } else {
      this.showError(response.error);
    }
  }

  private showError(message: string) {
    this.snackBar.open(message, 'Cerrar', { duration: 5000, panelClass: ['error-snackbar'] });
  }
}