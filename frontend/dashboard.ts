import { Component, computed, input, output, signal, ViewEncapsulation } from '@angular/core';

const metrics = [
  { name: 'New leads', icon: 'people', color: '#00846e', values: [12, 16, 14, 24, 18, 21, 30, 23, 26, 25, 38, 32, 36, 45] },
  { name: 'Emails sent', icon: 'send', color: '#5968cf', values: [10, 12, 9, 18, 12, 16, 24, 21, 20, 26, 30, 23, 29, 35] },
  { name: 'Replies', icon: 'reply', color: '#c57421', values: [1, 3, 1, 2, 4, 2, 4, 3, 6, 4, 3, 5, 8, 6] },
  { name: 'Meetings booked', icon: 'calendar', color: '#9b60cf', values: [0, 1, 0, 0, 1, 1, 2, 1, 2, 1, 0, 2, 3, 2] }
];

@Component({
  selector: 'gtm-dashboard',
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css',
  encapsulation: ViewEncapsulation.ShadowDom
})
export class Dashboard {
  email = input.required<string>();
  busy = input(false);
  error = input('');
  logout = output<void>();
  selected = signal(0);
  days = signal(14);
  section = signal('Overview');
  filter = signal('All activity');
  nav = [['Overview','grid'], ['Performance','trend'], ['Recent activity','clock']];
  events = [
    ['Maya Patel','Northstar','Meeting booked','12 min ago'],
    ['James Park','Forma','Replied','48 min ago'],
    ['Elena Ruiz','Orbit Labs','Email sent','2 hours ago'],
    ['Noah Chen','Stackline','New lead','3 hours ago'],
    ['Ava Shah','Relay','Replied','Yesterday']
  ];
  icons: Record<string,string> = {
    grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    trend:'M2 18l7-8 5 4 8-10 M15 4h7v7',
    clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2',
    people:'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M16 4q7 3 0 7 M18 15q4 1 4 6',
    send:'M22 2L9 15l-7-3z M22 2l-7 20-6-7',
    reply:'M10 5l-8 7 8 7v-5q8-1 12 5-1-10-12-10z',
    calendar:'M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18',
    exit:'M10 3H3v18h7 M9 12h13 M17 7l5 5-5 5',
    building:'M4 21V3h12v18H4 M16 9h5v12h-5 M8 8h4 M8 12h4 M8 16h4'
  };
  cards = computed(() => metrics.map(metric => {
    const values = metric.values.slice(-this.days());
    const total = values.reduce((a,b) => a+b);
    const max = Math.max(...values);
    return {...metric, values, total, spark: this.points(values, max, 100, 30)};
  }));
  current = computed(() => this.cards()[this.selected()]);
  step = computed(() => Math.ceil(Math.max(...this.current().values) / 4));
  line = computed(() => this.points(this.current().values, this.step()*4, 600, 176));
  dates = computed(() => Array.from({length:this.days()}, (_,i) => {
    const date = new Date();
    date.setDate(date.getDate() - this.days() + i + 1);
    return date.toLocaleDateString('en-US', {month:'short', day:'numeric'});
  }));

  points(values:number[], max:number, width:number, height:number) {
    return values.map((n,i) => (width*i/(values.length-1)) + ',' + (height-height*n/max)).join(' ');
  }

  navigate(name:string) {
    this.section.set(name);
    this.filter.set('All activity');
    this.selected.set(0);
    window.scrollTo(0,0);
  }
}
