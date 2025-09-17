// frontend/src/app/api.service.ts
import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../environments/environment';

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  private apiUrl = environment.apiUrl; // Define en environments/environment.ts, ej: 'http://localhost:8000/api'

  constructor(private http: HttpClient) {}

  identify(frames: Blob[]): Observable<any> {
    const formData = new FormData();
    frames.forEach((frame, index) => {
      formData.append(`photo${index}`, frame, `photo${index}.jpg`);
    });
    return this.http.post(`${this.apiUrl}/identify`, formData);
  }

  register(name: string, age: number, frames: Blob[]): Observable<any> {
    const formData = new FormData();
    formData.append('name', name);
    formData.append('age', age.toString());
    frames.forEach((frame, index) => {
      formData.append(`photo${index}`, frame, `photo${index}.jpg`);
    });
    return this.http.post(`${this.apiUrl}/register`, formData);
  }
}