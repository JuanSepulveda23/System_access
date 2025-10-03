// src/app/app.routes.ts
import { Routes } from '@angular/router';
import { WebcamCaptureComponent } from './components/webcam-capture/webcam-capture.component';

export const routes: Routes = [
  { path: '', component: WebcamCaptureComponent },
  { path: '**', redirectTo: '' }
];
