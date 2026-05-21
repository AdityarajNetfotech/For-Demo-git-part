import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Calendar, Plus, Check, X, Clock } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/auth/AuthContext";

export default function Appointments() {
  const { user } = useAuth();
  const [rows, setRows] = useState([]);
  const [patients, setPatients] = useState([]);
  const [open, setOpen] = useState(false);
  const today = new Date().toISOString().slice(0,10);
  const [form, setForm] = useState({ patient_id:"", doctor_username:"doctor", department:"Cardiology", date: today, time:"10:00", duration_min:30, type:"OPD", notes:"" });

  const load = () => api.get("/appointments").then((r) => setRows(r.data));
  useEffect(() => {
    load();
    api.get("/patients").then((r) => setPatients(r.data));
  }, []);

  const submit = async () => {
    try {
      const start = `${form.date}T${form.time}:00`;
      await api.post("/appointments", { ...form, start_time: start, duration_min: parseInt(form.duration_min) });
      toast.success("Appointment booked"); setOpen(false); load();
    } catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };

  const updateStatus = async (id, status) => {
    try { await api.put(`/appointments/${id}/status`, { status }); toast.success(status); load(); }
    catch { toast.error("Failed"); }
  };

  const statusBadge = (s) =>
    s === "Completed" ? "bg-emerald-50 text-emerald-700 border-emerald-200" :
    s === "InProgress" ? "bg-amber-100 text-amber-900 border-amber-200" :
    s === "CheckedIn" ? "bg-sky-100 text-sky-800 border-sky-200" :
    s === "Cancelled" || s === "NoShow" ? "bg-rose-50 text-rose-700 border-rose-200" :
                                          "bg-slate-100 text-slate-700 border-slate-200";

  const todayRows = rows.filter((a) => a.start_time.slice(0,10) === today);
  const upcoming = rows.filter((a) => a.start_time.slice(0,10) > today);

  const isReceptionist = user.role === "receptionist";
  const isDoctor = user.role === "doctor";

  return (
    <div className="space-y-6 fade-up" data-testid="appointments-page">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">{isDoctor ? "My Schedule" : "Appointments"}</h1>
          <p className="text-sm text-slate-500 mt-1">{todayRows.length} today · {upcoming.length} upcoming</p>
        </div>
        {(isReceptionist || isDoctor || user.role === "patient" || user.role === "hospital_admin") && (
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild><Button className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="book-appt-btn"><Plus className="w-4 h-4 mr-2" /> Book Appointment</Button></DialogTrigger>
            <DialogContent className="max-w-lg">
              <DialogHeader><DialogTitle>New Appointment</DialogTitle></DialogHeader>
              <div className="grid grid-cols-2 gap-3">
                <div className="col-span-2"><Label>Patient</Label>
                  <Select value={form.patient_id} onValueChange={(v)=>setForm({...form,patient_id:v})}>
                    <SelectTrigger data-testid="form-patient"><SelectValue placeholder="Select patient" /></SelectTrigger>
                    <SelectContent>{patients.slice(0,30).map(p=><SelectItem key={p.id} value={p.id}>{p.name} · {p.uhid}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
                <div><Label>Doctor</Label><Input value={form.doctor_username} onChange={(e)=>setForm({...form,doctor_username:e.target.value})} /></div>
                <div><Label>Department</Label><Input value={form.department} onChange={(e)=>setForm({...form,department:e.target.value})} /></div>
                <div><Label>Date</Label><Input type="date" value={form.date} onChange={(e)=>setForm({...form,date:e.target.value})} /></div>
                <div><Label>Time</Label><Input type="time" value={form.time} onChange={(e)=>setForm({...form,time:e.target.value})} /></div>
                <div><Label>Duration (min)</Label><Input type="number" value={form.duration_min} onChange={(e)=>setForm({...form,duration_min:e.target.value})} /></div>
                <div><Label>Type</Label>
                  <Select value={form.type} onValueChange={(v)=>setForm({...form,type:v})}><SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="OPD">OPD</SelectItem><SelectItem value="Follow-up">Follow-up</SelectItem><SelectItem value="Tele-consult">Tele-consult</SelectItem></SelectContent></Select>
                </div>
              </div>
              <DialogFooter><Button onClick={submit} className="bg-teal-700 hover:bg-teal-800 text-white">Book</Button></DialogFooter>
            </DialogContent>
          </Dialog>
        )}
      </div>

      <Card className="p-5 bg-white">
        <h3 className="font-outfit text-lg font-medium text-slate-900 mb-3 flex items-center gap-2"><Calendar className="w-4 h-4 text-teal-600" /> Today</h3>
        {todayRows.length === 0 ? <div className="text-sm text-slate-500 py-6 text-center">No appointments today</div> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="today-appts">
              <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                <th className="py-3 pr-4 font-semibold">Time</th><th className="py-3 pr-4 font-semibold">Patient</th><th className="py-3 pr-4 font-semibold">Doctor</th><th className="py-3 pr-4 font-semibold">Type</th><th className="py-3 pr-4 font-semibold">Status</th><th className="py-3 pr-4 font-semibold">Action</th>
              </tr></thead>
              <tbody>{todayRows.map((a) => (
                <tr key={a.id} className="border-b border-slate-100 hover:bg-slate-50" data-testid={`appt-${a.id}`}>
                  <td className="py-3 pr-4 font-mono text-xs tabular">{a.start_time.slice(11,16)}</td>
                  <td className="py-3 pr-4 font-medium text-slate-900">{a.patient_name}<div className="text-[11px] font-mono text-slate-500">{a.patient_uhid}</div></td>
                  <td className="py-3 pr-4 text-slate-700">{a.doctor_username}</td>
                  <td className="py-3 pr-4 text-slate-600">{a.type}</td>
                  <td className="py-3 pr-4"><Badge variant="outline" className={statusBadge(a.status)}>{a.status}</Badge></td>
                  <td className="py-3 pr-4">
                    <div className="flex gap-1">
                      {a.status === "Scheduled" && isReceptionist && <Button size="sm" variant="outline" onClick={()=>updateStatus(a.id, "CheckedIn")} data-testid={`checkin-${a.id}`}><Check className="w-3 h-3 mr-1" />Check-in</Button>}
                      {(a.status === "CheckedIn" || a.status === "Scheduled") && isDoctor && <Button size="sm" variant="outline" onClick={()=>updateStatus(a.id, "InProgress")}>Start</Button>}
                      {a.status === "InProgress" && isDoctor && <Button size="sm" variant="outline" onClick={()=>updateStatus(a.id, "Completed")}>Complete</Button>}
                      {a.status !== "Cancelled" && a.status !== "Completed" && <Button size="sm" variant="ghost" onClick={()=>updateStatus(a.id, "Cancelled")}><X className="w-3 h-3" /></Button>}
                    </div>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>

      {upcoming.length > 0 && (
        <Card className="p-5 bg-white">
          <h3 className="font-outfit text-lg font-medium text-slate-900 mb-3 flex items-center gap-2"><Clock className="w-4 h-4 text-teal-600" /> Upcoming</h3>
          <div className="space-y-2">
            {upcoming.slice(0,10).map((a) => (
              <div key={a.id} className="flex items-center justify-between p-3 bg-slate-50 rounded-lg">
                <div className="flex items-center gap-3 text-sm">
                  <span className="font-mono text-xs tabular text-slate-500">{a.start_time.slice(0,16).replace("T", " ")}</span>
                  <span className="font-medium text-slate-900">{a.patient_name}</span>
                  <span className="text-slate-500">·</span>
                  <span className="text-slate-700">{a.doctor_username}</span>
                </div>
                <Badge variant="outline" className={statusBadge(a.status)}>{a.status}</Badge>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
