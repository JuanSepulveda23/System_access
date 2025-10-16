// src/app/components/webcam-capture/webcam-capture.component.ts
import { Observable, throwError } from 'rxjs'; // Asegúrate de tener from aquí
import { catchError } from 'rxjs/operators'; // Agrega mergeMap, toArray

import { AfterViewInit, Component, ElementRef, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common'; // Para *ngIf, etc.
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';

import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { RegisterDialogComponent } from '../../register-dialog/register-dialog.component';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';

import { ApiService, RegisterResponse } from '../../api.service';
import { HttpClient } from '@angular/common/http';

@Component({
  selector: 'app-webcam-capture',
  standalone: true, // Mantenlo (o agrégalo si no está)
  imports: [
    CommonModule, // Para directivas como *ngIf
    MatButtonModule,
    MatCardModule,
    MatIconModule,
    MatProgressSpinnerModule,
    MatSnackBarModule, // Para snackbar
    MatDialogModule,
  ],
  templateUrl: './webcam-capture.component.html',
  styleUrls: ['./webcam-capture.component.scss']
})
export class WebcamCaptureComponent implements OnInit, AfterViewInit, OnDestroy {
  @ViewChild('videoElement', {static: false}) videoElement!: ElementRef<HTMLVideoElement>;
  @ViewChild('canvas', {static: false}) canvasElement!: ElementRef<HTMLCanvasElement>;

  private stream!: MediaStream;
  statusText = 'Inicializando...';

  ngOnInit(): void {}
  
  ngAfterViewInit(): void {
    setTimeout(() => this.initializeCamera(), 0);
  }

  ngOnDestroy(): void {
    this.stopCamera();
  }
 
  private stopCamera() {
    if (this.stream) {
      this.stream.getTracks().forEach(track => track.stop());
    }
  }

  private frames: Blob[] = [];

  isCapturing = false;
  isProcessing = false;
  previewImage: string | null = null;
  apiUrl: any;

  constructor(
    private apiService: ApiService,
    private snackBar: MatSnackBar,
    private dialog: MatDialog,
    private http: HttpClient
  ) {}


  async initializeCamera() {
    // Chequeo de disponibilidad
    if (!('mediaDevices' in navigator) || !navigator.mediaDevices.getUserMedia) {
      console.error("❌ getUserMedia no disponible en este navegador");
      this.statusText = "Cámara no disponible";
      return;
    }

    // Verifica que ViewChild exista
    if (!this.videoElement?.nativeElement) {
      console.error("❌ videoElement no encontrado");
      this.statusText = "Elemento de video no encontrado";
      return;
    }

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: true });
      this.videoElement.nativeElement.srcObject = this.stream;
      this.statusText = "Cámara activa";
    } catch (err) {
      console.error("❌ Error inicializando cámara:", err);
      this.statusText = "No se pudo iniciar la cámara";
    }
  }



  onClickVerify(): void {
    this.startCapture('identify');
  }

  onClickRegister(): void {
    this.snackBar.open('Por favor parpadea durante la captura para verificación de liveness', 'OK', { duration: 3000 });
    this.startCapture('register');
  }

  private async startCapture(mode: 'identify' | 'register') {
  this.frames = [];
  this.isCapturing = true;
  this.previewImage = null;
  this.statusText = 'Capturando ráfaga de frames...';

  // Loop síncrono con await para asegurar 30
  for (let i = 0; i < 30; i++) {
    await this.captureFrameSync(); // Await cada frame para no perder
    await new Promise(resolve => setTimeout(resolve, 50)); // Delay 50ms entre frames
  }

  this.isCapturing = false;
  this.processCapture(mode);
}

private async captureFrameSync(): Promise<void> {
    return new Promise(resolve => {
      const video = this.videoElement.nativeElement;
      const canvas = this.canvasElement.nativeElement;
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height);

      canvas.toBlob(blob => {
        if (blob) {
          this.frames.push(blob);
          if (!this.previewImage) {
            const reader = new FileReader();
            reader.onload = () => this.previewImage = reader.result as string;
            reader.readAsDataURL(blob);
          }
        }
        resolve();
      }, 'image/jpeg', 0.95);
    });
  }


  private async processCapture(mode: 'identify' | 'register') {
    while (this.frames.length < 30 && this.frames.length > 0) {
      this.frames.push(this.frames[this.frames.length - 1]);
    }

    if (this.frames.length === 0) {
      this.showErrorSnackBar('No se capturaron frames.');
      return;
    }

    this.isProcessing = true;
    this.statusText = 'Procesando con IA...';

    try {
      if (mode === 'identify') {
        const response = await this.apiService.identify(this.frames).toPromise();
        this.handleIdentifyResponse(response);
      } else {
        const dialogRef = this.dialog.open(RegisterDialogComponent);
        dialogRef.afterClosed().subscribe(result => {
          if (result) {
            this.apiService.register(result.name, result.age, this.frames).subscribe(
              response => this.handleRegisterResponse(response),
              err => this.showErrorSnackBar('Error en registro: ' + err.message)
            );
          } else {
            this.showErrorSnackBar('Registro cancelado.');
          }
        });
      }
    } catch (err: any) {
      this.showErrorSnackBar('Error en procesamiento: ' + err.message);
    } finally {
      this.isProcessing = false;
      this.statusText = '';
    }
  }

  private handleIdentifyResponse(response: any) {
    if (response.planar_alert) {
      this.snackBar.open('¡Atención! Se detectó riesgo de imagen plana.', 'OK', { duration: 5000 });
    }
    if (response.ok && response.match) {
      this.snackBar.open(`Bienvenido, ${response.name}!`, 'OK', { duration: 5000 });
    } else if (response.ok) {
      this.snackBar.open(`No reconocido (Score: ${response.score.toFixed(2)})`, 'OK', { duration: 5000 });
    } else {
      this.showErrorSnackBar(response.error);
    }
  }

  private handleRegisterResponse(response: any) {
  if (response.planar_alert) {
    this.snackBar.open('¡Atención! Se detectó riesgo de imagen plana.', 'OK', { duration: 5000 });
  }

  // Caso: ya estaba registrado
  if (response.alredy_registered) {
    const name = response.name || 'Usuario';
    this.snackBar.open(`El usuario ${name} ya se encuentra registrado. Si necesitas actualizar datos, contacta al administrador.`, 'Cerrar', { duration: 7000 });
    return;
  }

  // Registro exitoso normal
  if (response.ok) {
    const displayName = response.name || 'Usuario';
    this.snackBar.open(`¡Registro completado! Bienvenido(a) ${displayName}.`, 'Cerrar', { duration: 5000 });
  } else {
    // Mensaje de error más legible
    const err = typeof response.error === 'string' ? response.error : (response.message || 'Error en el registro');
    this.showErrorSnackBar(err);
  }
}

  private showErrorSnackBar(message: string) {
    this.snackBar.open(message, 'Cerrar', { duration: 5000, horizontalPosition: 'center', verticalPosition: 'top', panelClass: ['error-snackbar'] });
  }

  registerUser(name: string, age: number, frames: Blob[]): Observable<any> {
    const formData = new FormData();
    formData.append('name', name);
    formData.append('age', age.toString());
    frames.forEach(frame => formData.append('photos', frame, 'photo.jpg'));

    return this.http.post<RegisterResponse>(`${this.apiUrl}/register`, formData)
      .pipe(catchError(err => throwError(() => new Error(err.error?.error || 'Error desconocido'))));
  }
}

