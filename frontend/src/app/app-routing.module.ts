import { NgModule } from '@angular/core';
import { RouterModule, Routes } from '@angular/router';
import { WebcamCaptureComponent } from './webcam-capture/webcam-capture.component';

const routes: Routes = [
  { path: '', component: WebcamCaptureComponent },
  // otras rutas...
];

@NgModule({
  imports: [RouterModule.forRoot(routes)],
  exports: [RouterModule]
})
export class AppRoutingModule {}
