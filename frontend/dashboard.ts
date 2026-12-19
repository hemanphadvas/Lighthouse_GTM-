import { NgTemplateOutlet } from '@angular/common';
import { Component, input, output, signal, ViewEncapsulation } from '@angular/core';

interface Summary { id:string; name:string; demo:boolean; updated:string }
interface Email { day:number; subject:string; body:string }
interface Draft { to:string; sendable:boolean; status:string; emails:Email[] }
interface Setup {
  sender:Record<string,string>; csv:string; sample:boolean; suppression:string;
}
interface Question {
  id:string; text:string; options:string[]; why_asked:string; type:string; fills_field:string;
}
interface Strategy {
  summary:string; positioning:string; messaging:string[]; assumptions_to_test:string[];
  icps:{rank:number; name:string; why:string; urgency:string; budget:string; reachability:string; triggers?:string[]; citations?:string[]}[];
  personas:{title:string; pains?:string[]; what_they_care_about:string}[];
  channels:{channel:string; why:string}[]; seven_day_plan:{day:number; task:string}[];
}
interface Lead {
  origin:string; company:{name:string}; contact:{name:string; title:string; email_status:string};
  score:{total:number; notes:string[]; parts:Record<string,{points:number; evidence:string}>};
}
interface State {
  intake:{company_name:string; website_url:string; pitch_text:string; goal:string; target_preferences:string; competitors:string; site:{pages:{url:string}[]; skipped:{url:string;reason:string}[]};
    deck?:{filename:string; slides:unknown[]; images:unknown[]}};
  profile:Record<string,{value:string; confidence:number; evidence:string}>;
  setup:Setup; questions:Question[]; warnings:string[];
  answers:Partial<Record<string,string|string[]>>; edits:Partial<Record<string,string>>;
  stale?:boolean; strategy?:Strategy; drafts?:Draft[]; leads?:Lead[]; footer?:string;
  dropped?:{lead:string;reason:string}[];
  competitors?:{competitor:{name:string}; overlap_score:number; why_competitor:string; counter_move:string;
    signals:{summary:string;url:string;date:string;implication:string}[]; signals_dropped:number}[];
}
interface Project extends Summary { revision:number; state:State }

@Component({
  imports:[NgTemplateOutlet], selector:'gtm-dashboard', templateUrl:'./dashboard.html', styleUrl:'./dashboard.css',
  encapsulation:ViewEncapsulation.ShadowDom
})
export class Dashboard {
  email = input.required<string>();
  busy = input(false);
  error = input('');
  logout = output<void>();
  tabs = ['Inputs','Analysis','Questions','Answers','Strategy','Leads & drafts','Final report'];
  titles = ['Tell us about your company','Review your profile','Follow-up questions','Your answers',
            'Go-to-market strategy','Leads & drafts','Final report'];
  fields = ['company_name','business_model','product_layer','vertical','sales_motion','economic_buyer',
            'end_user','pricing_model','acv_band','stage','traction','pain','value_prop'];
  weights = ['icp_fit','persona_fit','timing','pain_match','reachability'];
  pending = signal('');
  issue = signal('');
  notice = signal('');
  tab = 0;
  projects:Summary[] = [];
  project?:Project;
  demo = false;
  model = '';
  inputs:Record<string,string> = {};
  sender:Record<string,string> = {};
  sample = false;
  suppression = '';
  keepCsv = false;
  deck?:File;
  csv?:File;
  answers:State['answers'] = {};
  edits:State['edits'] = {};
  lead = 0;
  messages:Email[] = [];
  dirty = false;
  changed = false;
  get s() { return this.project?.state }
  get approved() { return this.s?.drafts?.filter(d=>d.status==='approved').length ?? 0 }
  get mode() { return this.project?.demo ?? this.demo }

  async ngOnInit() {
    await this.run('Opening workspace', async () => {
      const data = await this.api('');
      this.projects = data.projects;
      this.demo = data.demo;
      this.model = data.model;
      const id = location.hash.slice(1);
      if (id && this.projects.some(p=>p.id===id)) this.open(await this.api(id+'/'));
      else this.sender = {email:this.email()};
    });
  }

  async api(path:string, body?:FormData|object, download?:string) {
    const headers = new Headers();
    let payload:BodyInit|undefined;
    if (body) {
      headers.set('X-CSRFToken',document.cookie.match(/(?:^|; *)csrftoken=([^;]+)/)?.[1] ?? '');
      if (body instanceof FormData) payload = body;
      else {
        headers.set('Content-Type','application/json');
        payload = JSON.stringify(body);
      }
    }
    const response = await fetch('/api/projects/'+path, {headers,method:body?'POST':'GET',body:payload});
    if (response.status===401) location.replace('/login/');
    if (!response.ok) {
      const data = await response.json().catch(()=>({}));
      throw new Error(data.error || (response.status===504
        ? 'This step took longer than the server allows. Try again.'
        : `Could not complete this step (error ${response.status}). Please try again.`));
    }
    if (download) {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await response.blob());
      a.download = 'lighthouse-'+download;
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),30000);
      return;
    }
    return response.json();
  }

  async run(message:string, work:()=>Promise<void>) {
    if (this.pending()) return;
    this.pending.set(message);
    this.issue.set('');
    this.notice.set('');
    try { await work() }
    catch (e) { this.issue.set(e instanceof Error ? e.message : 'Try again.') }
    finally { this.pending.set('') }
  }

  label(key:string) { return key.replaceAll('_',' ') }
  date(value:string) { return new Date(value).toLocaleDateString(undefined,{day:'numeric',month:'short'}) }
  selectProject(id:string) {
    if ((this.dirty || this.changed) && !confirm('Leave without saving your changes?')) return;
    if (!id) { history.replaceState(null,'','/app/'); location.reload(); return }
    void this.run('Opening project', async()=>this.open(await this.api(id+'/')));
  }
  open(p:Project) {
    this.project = p;
    const state = p.state;
    const {site,deck,...inputs} = state.intake;
    this.inputs = inputs;
    this.sender = {...state.setup.sender};
    this.suppression = state.setup.suppression;
    this.sample = state.setup.sample;
    this.keepCsv = !!state.setup.csv;
    this.csv = this.deck = undefined;
    this.edits = {...state.edits};
    this.answers = {...state.answers};
    this.changed = false;
    this.chooseLead(0,true);
    history.replaceState(null,'','#'+p.id);
    this.go(state.stale ? 3 : state.strategy ? 4 : 1);
  }
  go(i:number) {
    if (this.dirty && i!==5) {
      if (!confirm('Discard unsaved email changes?')) return;
      this.chooseLead(this.lead,true);
    }
    this.tab = i;
    this.notice.set(''); this.issue.set('');
    window.scrollTo(0,0);
    requestAnimationFrame(()=>document.querySelector('gtm-dashboard')?.shadowRoot
      ?.querySelectorAll('nav button')[i]?.scrollIntoView({block:'nearest',inline:'center'}));
  }
  setup() {
    const fd = new FormData();
    for (const [key,value] of Object.entries(this.sender)) fd.set('sender_'+key,value);
    if (this.csv) fd.set('leads_csv',this.csv);
    fd.set('keep_csv',String(this.keepCsv));
    fd.set('use_sample',String(this.sample));
    fd.set('do_not_contact',this.suppression);
    return fd;
  }
  analyze() {
    const fd = this.setup();
    for (const [key,value] of Object.entries(this.inputs)) fd.set(key,value);
    if (this.deck) fd.set('deck',this.deck);
    void this.run('Reading sources and building your profile',async()=>{
      const p:Project = await this.api('analyze/',fd);
      this.projects.unshift(p);
      this.open(p);
    });
  }
  toggle(id:string,value:string,on:boolean) {
    const values = new Set(this.answers[id] || []);
    if (on) values.add(value); else values.delete(value);
    this.answers[id] = Array.from(values);
    this.changed = true;
  }
  save(action:string) {
    const p = this.project!;
    if (action==='strategy' && this.s?.strategy &&
        !confirm('Replace the current strategy and clear its competitor report, drafts and approvals?')) return;
    if (action==='leads' && this.s?.drafts &&
        !confirm('Replace all current sequences and reset their approvals?')) return;
    const labels:Record<string,string> = {inputs:'Saving progress',strategy:'Building your GTM strategy',competitors:'Researching competitors',
      leads:'Scoring leads and writing sequences',approve:'Approving sequence',save:'Saving draft'};
    const review = action==='approve'||action==='save';
    let body:object = {revision:p.revision};
    if (action==='strategy' || action==='inputs') body = {...body,answers:this.answers,edits:this.edits};
    if (action==='leads') {
      const fd = this.setup();
      fd.set('revision',String(p.revision));
      body = fd;
    }
    if (review) body = {...body,index:this.lead,emails:this.messages,approved:action==='approve'};
    void this.run(labels[action],async()=>{
      const next:Project = await this.api(p.id+'/'+(review?'review':action)+'/',body);
      this.project = next;
      this.projects = [next,...this.projects.filter(item=>item.id!==next.id)];
      if (action==='inputs') { this.changed=false; this.notice.set('Profile and answers saved.') }
      if (action==='strategy') { this.changed=false; this.go(4) }
      if (action==='leads') {
        this.keepCsv = !!next.state.setup.csv; this.csv=undefined;
        this.chooseLead(0,true); this.go(5);
      }
      if (review) {
        this.chooseLead(this.lead,true);
        this.notice.set(action==='approve'?'Sequence approved. Nothing was sent.':'Saved as a pending draft.');
      }
      if (action==='competitors') this.notice.set('Competitor report updated.');
    });
  }
  chooseLead(i:number,force=false) {
    if (!force && this.dirty && !confirm('Discard unsaved email changes?')) return;
    this.lead=i;
    this.messages=(this.s?.drafts?.[i]?.emails||[]).map(e=>({...e,body:e.body.slice(0,-this.s!.footer!.length)}));
    this.dirty=false;
    this.notice.set('');
  }
  download(file:string) {
    void this.run('Preparing download',async()=>{await this.api(this.project!.id+'/download/'+file+'/',undefined,file)});
  }
}
