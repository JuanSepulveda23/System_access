import { Component } from '@angular/core';
import { WebcamImage, WebcamInitError, WebcamUtil } from 'ngx-webcam';
import { Subject, Observable } from 'rxjs';

@Component({
  selector: 'app-webcam-capture',
  template: `<webcam (imageCaptured)="handleImage($event)"></webcam>
             <button mat-raised-button (click)="triggerSnapshot()">Tomar Foto</button>`,
})
export class WebcamCaptureComponent {
  public trigger: Subject<void> = new Subject<void>();
  public webcamImage: WebcamImage | null = null;

  triggerSnapshot(): void {
    this.trigger.next();
  }

  handleImage(webcamImage: WebcamImage): void {
    this.webcamImage = webcamImage;
    // Envía la imagen como base64 al backend
    this.sendToBackend(webcamImage.imageAsBase64);
  }

  sendToBackend(base64Image: string): void {
    // Usa HttpClient para POST a tu backend route, ej. /verify o /enroll
    this.http.post('/api/verify', { image: base64Image }).subscribe(response => {
      console.log('Resultado:', response);  // Maneja: { isEmployee: true, name: 'Juan', info: {...} } o { unknown: true, socialInfo: {...} }
    });
  }
}
