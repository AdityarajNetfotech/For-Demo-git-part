import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Search, Plus, UserPlus } from "lucide-react";
import { toast } from "sonner";

const DEPARTMENTS = ["All", "Cardiology", "Neurology", "Orthopedics", "Pediatrics", "Oncology", "General Medicine", "Emergency"];
const STATUSES = ["All", "Active", "Admitted", "Discharged", "OPD"];

export default function PatientRegistry() {
  const nav = useNavigate();
  const [patients, setPatients] = useState([]);
  const [q, setQ] = useState("");
  const [dept, setDept] = useState("All");
  const [status, setStatus] = useState("All");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name:"", age:"", gender:"Male", phone:"", department:"Cardiology", insurance_provider:"Self-Pay", status:"Active", blood_group:"O+", allergies:"" });

  const load = () => api.get("/patients").then((r) => setPatients(r.data));
  useEffect(() => {
    load();
    const onChange = () => load();
    window.addEventListener("hms:hospital-changed", onChange);
    return () => window.removeEventListener("hms:hospital-changed", onChange);
  }, []);

  const filtered = useMemo(() => {
    return patients.filter((p) => {
      if (q && !(p.name.toLowerCase().includes(q.toLowerCase()) || p.uhid.toLowerCase().includes(q.toLowerCase()))) return false;
      if (dept !== "All" && p.department !== dept) return false;
      if (status !== "All" && p.status !== status) return false;
      return true;
    });
  }, [patients, q, dept, status]);

  const submit = async () => {
    try {
      await api.post("/patients", { ...form, age: parseInt(form.age) || 0 });
      toast.success("Patient registered");
      setOpen(false);
      setForm({ name:"", age:"", gender:"Male", phone:"", department:"Cardiology", insurance_provider:"Self-Pay", status:"Active", blood_group:"O+", allergies:"" });
      load();
    } catch (e) {
      toast.error("Failed to register patient");
    }
  };

  const statusBadge = (s) => {
    if (s === "Admitted") return "bg-sky-100 text-sky-800 border-sky-200";
    if (s === "Discharged") return "bg-slate-100 text-slate-700 border-slate-200";
    if (s === "OPD") return "bg-amber-100 text-amber-800 border-amber-200";
    return "bg-emerald-100 text-emerald-800 border-emerald-200";
  };

  return (
    <div className="space-y-6 fade-up" data-testid="patients-page">
      <div className="flex items-end justify-between flex-wrap gap-4">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Patient Registry</h1>
          <p className="text-sm text-slate-500 mt-1">{filtered.length} of {patients.length} records</p>
        </div>
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger asChild>
            <Button className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="add-patient-btn">
              <UserPlus className="w-4 h-4 mr-2" /> Register Patient
            </Button>
          </DialogTrigger>
          <DialogContent className="max-w-lg">
            <DialogHeader><DialogTitle>Register New Patient</DialogTitle></DialogHeader>
            <div className="grid grid-cols-2 gap-3">
              <div className="col-span-2"><Label>Full Name</Label><Input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} data-testid="form-name" /></div>
              <div><Label>Age</Label><Input type="number" value={form.age} onChange={(e)=>setForm({...form,age:e.target.value})} data-testid="form-age" /></div>
              <div><Label>Gender</Label>
                <Select value={form.gender} onValueChange={(v)=>setForm({...form,gender:v})}>
                  <SelectTrigger data-testid="form-gender"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="Male">Male</SelectItem><SelectItem value="Female">Female</SelectItem><SelectItem value="Other">Other</SelectItem></SelectContent>
                </Select>
              </div>
              <div className="col-span-2"><Label>Phone</Label><Input value={form.phone} onChange={(e)=>setForm({...form,phone:e.target.value})} data-testid="form-phone" /></div>
              <div><Label>Department</Label>
                <Select value={form.department} onValueChange={(v)=>setForm({...form,department:v})}>
                  <SelectTrigger data-testid="form-dept"><SelectValue /></SelectTrigger>
                  <SelectContent>{DEPARTMENTS.slice(1).map((d)=><SelectItem key={d} value={d}>{d}</SelectItem>)}</SelectContent>
                </Select>
              </div>
              <div><Label>Insurance</Label><Input value={form.insurance_provider} onChange={(e)=>setForm({...form,insurance_provider:e.target.value})} data-testid="form-insurance" /></div>
              <div><Label>Blood Group</Label><Input value={form.blood_group} onChange={(e)=>setForm({...form,blood_group:e.target.value})} /></div>
              <div><Label>Allergies</Label><Input value={form.allergies} onChange={(e)=>setForm({...form,allergies:e.target.value})} /></div>
            </div>
            <DialogFooter>
              <Button onClick={submit} className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="form-submit">Save Patient</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>

      <Card className="p-5 bg-white">
        <div className="flex flex-wrap gap-3 mb-4">
          <div className="relative flex-1 min-w-[240px]">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <Input placeholder="Search by name or UHID…" value={q} onChange={(e)=>setQ(e.target.value)} className="pl-9" data-testid="patient-search" />
          </div>
          <Select value={dept} onValueChange={setDept}>
            <SelectTrigger className="w-44" data-testid="filter-dept"><SelectValue placeholder="Department" /></SelectTrigger>
            <SelectContent>{DEPARTMENTS.map((d)=><SelectItem key={d} value={d}>{d}</SelectItem>)}</SelectContent>
          </Select>
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger className="w-36" data-testid="filter-status"><SelectValue placeholder="Status" /></SelectTrigger>
            <SelectContent>{STATUSES.map((s)=><SelectItem key={s} value={s}>{s}</SelectItem>)}</SelectContent>
          </Select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="patients-table">
            <thead>
              <tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
                <th className="py-3 pr-4 font-semibold">UHID</th>
                <th className="py-3 pr-4 font-semibold">Name</th>
                <th className="py-3 pr-4 font-semibold">Age / Sex</th>
                <th className="py-3 pr-4 font-semibold">Department</th>
                <th className="py-3 pr-4 font-semibold">Insurance</th>
                <th className="py-3 pr-4 font-semibold">Status</th>
                <th className="py-3 pr-4 font-semibold">Phone</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((p) => (
                <tr
                  key={p.id}
                  onClick={() => nav(`/patients/${p.id}`)}
                  className="border-b border-slate-100 hover:bg-teal-50/50 cursor-pointer transition-colors"
                  data-testid={`patient-row-${p.uhid}`}
                >
                  <td className="py-3 pr-4 font-mono text-xs text-slate-700 tabular">{p.uhid}</td>
                  <td className="py-3 pr-4 font-medium text-slate-900">{p.name}</td>
                  <td className="py-3 pr-4 text-slate-600 tabular">{p.age} / {p.gender[0]}</td>
                  <td className="py-3 pr-4 text-slate-700">{p.department}</td>
                  <td className="py-3 pr-4 text-slate-600">{p.insurance_provider}</td>
                  <td className="py-3 pr-4">
                    <Badge variant="outline" className={statusBadge(p.status)}>{p.status}</Badge>
                  </td>
                  <td className="py-3 pr-4 text-slate-600 tabular">{p.phone}</td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr><td colSpan={7} className="py-10 text-center text-slate-500">No patients match your filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
