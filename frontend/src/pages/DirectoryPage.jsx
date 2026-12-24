import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Building2,
  Clock,
  FilePlus2,
  FilterX,
  Mail,
  MapPin,
  Phone,
  RefreshCw,
  Search,
  UserCheck,
  X,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { getErrorMessage, listClinics, listDoctors } from "../lib/api";
import { canCreateReferrals } from "./referralOperations";

const EMPTY_LIST = [];

export default function DirectoryPage() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState("facilities");
  const [facilityQuery, setFacilityQuery] = useState("");
  const [localityFilter, setLocalityFilter] = useState("all");
  const [specialityFilter, setSpecialityFilter] = useState("all");
  const [selectedClinicId, setSelectedClinicId] = useState(null);

  const [clinicianQuery, setClinicianQuery] = useState("");
  const [clinicianFacilityFilter, setClinicianFacilityFilter] = useState("all");
  const [specializationFilter, setSpecializationFilter] = useState("all");

  const {
    data: clinicsData,
    isLoading: loadingClinics,
    error: errorClinics,
    refetch: refetchClinics,
  } = useQuery({
    queryKey: ["clinics"],
    queryFn: () => listClinics(),
  });

  const {
    data: doctorsData,
    isLoading: loadingDoctors,
    error: errorDoctors,
    refetch: refetchDoctors,
  } = useQuery({
    queryKey: ["doctors"],
    queryFn: () => listDoctors(),
  });

  const clinics = clinicsData || EMPTY_LIST;
  const doctors = doctorsData || EMPTY_LIST;
  const canCreate = canCreateReferrals(user?.role);

  const localities = useMemo(
    () => [...new Set(clinics.map((c) => c.locality).filter(Boolean))].sort((a, b) => a.localeCompare(b)),
    [clinics]
  );

  const specialities = useMemo(
    () => [...new Set(clinics.flatMap((c) => c.specialities || []).filter(Boolean))].sort((a, b) => a.localeCompare(b)),
    [clinics]
  );

  const specializations = useMemo(
    () => [...new Set(doctors.map((d) => d.specialization).filter(Boolean))].sort((a, b) => a.localeCompare(b)),
    [doctors]
  );

  const filteredClinics = useMemo(() => {
    const q = facilityQuery.trim().toLowerCase();
    return clinics.filter((c) => {
      if (localityFilter !== "all" && c.locality !== localityFilter) return false;
      if (specialityFilter !== "all" && !(c.specialities || []).includes(specialityFilter)) return false;
      if (!q) return true;
      return (
        (c.name || "").toLowerCase().includes(q) ||
        (c.id || "").toLowerCase().includes(q) ||
        (c.address || "").toLowerCase().includes(q) ||
        (c.locality || "").toLowerCase().includes(q) ||
        (c.specialities || []).some((s) => s.toLowerCase().includes(q))
      );
    });
  }, [clinics, facilityQuery, localityFilter, specialityFilter]);

  const filteredDoctors = useMemo(() => {
    const q = clinicianQuery.trim().toLowerCase();
    return doctors.filter((d) => {
      if (clinicianFacilityFilter !== "all" && d.clinic_id !== clinicianFacilityFilter) return false;
      if (specializationFilter !== "all" && d.specialization !== specializationFilter) return false;
      if (!q) return true;
      return (
        (d.name || "").toLowerCase().includes(q) ||
        (d.id || "").toLowerCase().includes(q) ||
        (d.specialization || "").toLowerCase().includes(q) ||
        (d.qualification || "").toLowerCase().includes(q) ||
        (d.clinic_name || "").toLowerCase().includes(q)
      );
    });
  }, [doctors, clinicianQuery, clinicianFacilityFilter, specializationFilter]);

  const selectedClinic = useMemo(
    () => clinics.find((c) => c.id === selectedClinicId) || null,
    [clinics, selectedClinicId]
  );

  const selectedClinicDoctors = useMemo(() => {
    if (!selectedClinic) return EMPTY_LIST;
    return doctors.filter((d) => d.clinic_id === selectedClinic.id);
  }, [doctors, selectedClinic]);

  const activeFacilityFilters = [
    ...(facilityQuery.trim() ? [{ label: `Search: ${facilityQuery.trim()}`, clear: () => setFacilityQuery("") }] : []),
    ...(localityFilter !== "all" ? [{ label: `Locality: ${localityFilter}`, clear: () => setLocalityFilter("all") }] : []),
    ...(specialityFilter !== "all" ? [{ label: `Speciality: ${specialityFilter}`, clear: () => setSpecialityFilter("all") }] : []),
  ];

  const activeClinicianFilters = [
    ...(clinicianQuery.trim() ? [{ label: `Search: ${clinicianQuery.trim()}`, clear: () => setClinicianQuery("") }] : []),
    ...(clinicianFacilityFilter !== "all" ? [{ label: `Facility: ${clinicianFacilityFilter}`, clear: () => setClinicianFacilityFilter("all") }] : []),
    ...(specializationFilter !== "all" ? [{ label: `Specialty: ${specializationFilter}`, clear: () => setSpecializationFilter("all") }] : []),
  ];

  const clearFacilityFilters = () => {
    setFacilityQuery("");
    setLocalityFilter("all");
    setSpecialityFilter("all");
  };

  const clearClinicianFilters = () => {
    setClinicianQuery("");
    setClinicianFacilityFilter("all");
    setSpecializationFilter("all");
  };

  const openFacilityClinicians = (clinicId) => {
    setClinicianFacilityFilter(clinicId);
    setActiveTab("clinicians");
  };

  return (
    <div className="ops-register space-y-5" data-testid="directory-root">
      <header className="ops-page-heading">
        <div>
          <p className="ops-eyebrow">COORDINATION / DIRECTORY</p>
          <h1>Facility &amp; Clinician Directory</h1>
          <p className="ops-page-heading__description">
            Browse authorized referral destinations, facility details, and specialist clinicians for handover routing.
          </p>
          <div
            className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800"
            data-testid="directory-synthetic-data-badge"
          >
            <AlertCircle className="h-3 w-3" aria-hidden="true" />
            Synthetic Demo Data — No real patient, clinic, or doctor information
          </div>
        </div>
        <div className="ops-page-heading__actions">
          {canCreate && (
            <Link className="cb-button cb-button--primary" to="/app/new">
              <FilePlus2 aria-hidden="true" /> New referral
            </Link>
          )}
        </div>
      </header>

      {/* Directory Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-200" role="tablist" aria-label="Directory sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "facilities"}
          onClick={() => setActiveTab("facilities")}
          data-testid="directory-tab-facilities"
          className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-semibold border-b-2 transition-colors ${
            activeTab === "facilities"
              ? "border-[#2F6B4F] text-[#1E4634]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <Building2 className="h-4 w-4" aria-hidden="true" />
          Facilities ({clinics.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "clinicians"}
          onClick={() => setActiveTab("clinicians")}
          data-testid="directory-tab-clinicians"
          className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-semibold border-b-2 transition-colors ${
            activeTab === "clinicians"
              ? "border-[#2F6B4F] text-[#1E4634]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <UserCheck className="h-4 w-4" aria-hidden="true" />
          Clinicians ({doctors.length})
        </button>
      </div>

      {/* FACILITIES TAB */}
      {activeTab === "facilities" && (
        <div className="space-y-5" data-testid="facilities-directory-panel">
          <section className="ops-filter-panel" aria-label="Facility search and filters">
            <div className="ops-filter-panel__search">
              <Search aria-hidden="true" />
              <label className="sr-only" htmlFor="facility-search">Search facilities</label>
              <input
                id="facility-search"
                value={facilityQuery}
                onChange={(e) => setFacilityQuery(e.target.value)}
                placeholder="Search facility name, ID, locality, address, or speciality"
              />
              {facilityQuery && (
                <button type="button" onClick={() => setFacilityQuery("")} aria-label="Clear facility search">
                  <X aria-hidden="true" />
                </button>
              )}
            </div>
            <div className="ops-filter-panel__controls">
              <label>
                Locality
                <select value={localityFilter} onChange={(e) => setLocalityFilter(e.target.value)}>
                  <option value="all">All localities</option>
                  {localities.map((loc) => (
                    <option key={loc} value={loc}>{loc}</option>
                  ))}
                </select>
              </label>
              <label>
                Speciality
                <select value={specialityFilter} onChange={(e) => setSpecialityFilter(e.target.value)}>
                  <option value="all">All specialities</option>
                  {specialities.map((spec) => (
                    <option key={spec} value={spec}>{spec}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="ops-filter-panel__footer">
              <span>
                {loadingClinics
                  ? "Loading facilities…"
                  : `${filteredClinics.length} of ${clinics.length} facilit${clinics.length === 1 ? "y" : "ies"}`}
              </span>
              {activeFacilityFilters.length > 0 && (
                <button className="ops-clear-filters" type="button" onClick={clearFacilityFilters}>
                  <FilterX aria-hidden="true" /> Clear all
                </button>
              )}
            </div>
            {activeFacilityFilters.length > 0 && (
              <ul className="ops-filter-chips" aria-label="Active facility filters">
                {activeFacilityFilters.map((f) => (
                  <li key={f.label}>
                    <span>{f.label}</span>
                    <button type="button" onClick={f.clear} aria-label={`Remove ${f.label} filter`}>
                      <X aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {loadingClinics && (
            <div className="ops-register-loading" aria-busy="true" role="status">
              <span>Loading facility directory…</span>
              <div className="ops-register-loading__row" />
            </div>
          )}

          {errorClinics && (
            <section className="ops-error" role="alert" data-testid={TEST_IDS.errorState}>
              <AlertCircle aria-hidden="true" />
              <div>
                <strong>Unable to load facilities</strong>
                <p>{getErrorMessage(errorClinics, "Check the server connection and try again.")}</p>
                <button type="button" onClick={() => refetchClinics()}>
                  <RefreshCw aria-hidden="true" /> Try again
                </button>
              </div>
            </section>
          )}

          {!loadingClinics && !errorClinics && filteredClinics.length === 0 && (
            <section className="ops-register-empty" data-testid={TEST_IDS.emptyState}>
              <Building2 aria-hidden="true" />
              <h2>No matching facilities</h2>
              <p>Adjust or clear your search and locality filters to see available facilities.</p>
              {activeFacilityFilters.length > 0 && (
                <button type="button" onClick={clearFacilityFilters}>Clear filters</button>
              )}
            </section>
          )}

          {!loadingClinics && !errorClinics && filteredClinics.length > 0 && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
              <div className={selectedClinic ? "lg:col-span-7 space-y-3" : "lg:col-span-12 grid grid-cols-1 md:grid-cols-2 gap-4"}>
                {filteredClinics.map((clinic) => {
                  const isSelected = selectedClinicId === clinic.id;
                  const facilityDoctorCount = doctors.filter((d) => d.clinic_id === clinic.id).length;
                  return (
                    <article
                      key={clinic.id}
                      data-testid={`facility-card-${clinic.id}`}
                      className={`bg-white border rounded-xl p-5 shadow-sm transition-colors ${
                        isSelected
                          ? "border-[#2F6B4F] ring-2 ring-[#2F6B4F]/20"
                          : "border-slate-200 hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-mono text-xs text-slate-600 bg-slate-100 px-2 py-0.5 rounded">
                              {clinic.id}
                            </span>
                            <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
                              {clinic.locality}{clinic.city ? `, ${clinic.city}` : ""}
                            </span>
                          </div>
                          <h2 className="text-base font-bold text-slate-900 mt-1.5">{clinic.name}</h2>
                        </div>
                        <button
                          type="button"
                          onClick={() => setSelectedClinicId(isSelected ? null : clinic.id)}
                          className="text-xs font-semibold text-[#2F6B4F] hover:underline shrink-0"
                        >
                          {isSelected ? "Close details" : "Inspect"}
                        </button>
                      </div>

                      <div className="mt-3 space-y-1.5 text-xs text-slate-600">
                        <div className="flex items-start gap-2">
                          <MapPin className="h-3.5 w-3.5 text-slate-400 shrink-0 mt-0.5" aria-hidden="true" />
                          <span>
                            {clinic.address}
                            {clinic.state ? `, ${clinic.state}` : ""}
                            {clinic.pincode ? ` ${clinic.pincode}` : ""}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                          {clinic.phone && (
                            <span className="inline-flex items-center gap-1.5">
                              <Phone className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                              {clinic.phone}
                            </span>
                          )}
                          {clinic.email && (
                            <span className="inline-flex items-center gap-1.5">
                              <Mail className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                              {clinic.email}
                            </span>
                          )}
                        </div>
                      </div>

                      {Array.isArray(clinic.specialities) && clinic.specialities.length > 0 && (
                        <div className="mt-3 pt-3 border-t border-slate-100 flex flex-wrap gap-1.5">
                          {clinic.specialities.map((spec) => (
                            <span
                              key={spec}
                              className="text-[11px] bg-slate-50 text-slate-700 border border-slate-200/80 px-2 py-0.5 rounded"
                            >
                              {spec}
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between gap-2 text-xs">
                        <button
                          type="button"
                          onClick={() => openFacilityClinicians(clinic.id)}
                          className="font-semibold text-[#2F6B4F] hover:underline"
                        >
                          View clinicians ({facilityDoctorCount})
                        </button>
                        {canCreate && (
                          <Link
                            to={`/app/new?clinicId=${encodeURIComponent(clinic.id)}`}
                            className="inline-flex items-center gap-1 font-semibold text-slate-700 hover:text-[#2F6B4F]"
                          >
                            Start referral <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                          </Link>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>

              {selectedClinic && (
                <aside
                  className="lg:col-span-5 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4"
                  aria-label={`Facility details for ${selectedClinic.name}`}
                  data-testid="facility-detail-panel"
                >
                  <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3">
                    <div>
                      <span className="font-mono text-xs text-slate-500">{selectedClinic.id}</span>
                      <h3 className="text-base font-bold text-slate-900 mt-0.5">{selectedClinic.name}</h3>
                      <p className="text-xs text-slate-600 mt-0.5">
                        {selectedClinic.locality}, {selectedClinic.city}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setSelectedClinicId(null)}
                      aria-label="Close facility details"
                      className="p-1.5 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="space-y-2 text-xs text-slate-700">
                    <div><strong>Address:</strong> {selectedClinic.address}</div>
                    <div><strong>Phone:</strong> {selectedClinic.phone}</div>
                    <div><strong>Email:</strong> {selectedClinic.email}</div>
                  </div>

                  <div className="border-t border-slate-100 pt-3 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-semibold text-slate-700">
                        Clinicians at this facility ({selectedClinicDoctors.length})
                      </h4>
                    </div>
                    {selectedClinicDoctors.length === 0 ? (
                      <p className="text-xs text-slate-500">No clinicians are listed for this facility.</p>
                    ) : (
                      <ul className="space-y-2">
                        {selectedClinicDoctors.map((doc) => (
                          <li
                            key={doc.id}
                            className="rounded-lg border border-slate-200/80 bg-slate-50/70 p-3 text-xs space-y-1"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <strong className="text-slate-900">{doc.name}</strong>
                              <span className="font-mono text-[11px] text-slate-500">{doc.id}</span>
                            </div>
                            <div className="text-emerald-800 font-medium">{doc.specialization}</div>
                            <div className="text-slate-600">{doc.qualification}</div>
                            {doc.availability && (
                              <div className="text-slate-500 inline-flex items-center gap-1">
                                <Clock className="h-3 w-3" aria-hidden="true" /> {doc.availability}
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {canCreate && (
                    <div className="pt-2 border-t border-slate-100">
                      <Link
                        to={`/app/new?clinicId=${encodeURIComponent(selectedClinic.id)}`}
                        className="cb-button cb-button--primary w-full justify-center"
                      >
                        Start referral to this facility <ArrowRight aria-hidden="true" />
                      </Link>
                    </div>
                  )}
                </aside>
              )}
            </div>
          )}
        </div>
      )}

      {/* CLINICIANS TAB */}
      {activeTab === "clinicians" && (
        <div className="space-y-5" data-testid="clinicians-directory-panel">
          <section className="ops-filter-panel" aria-label="Clinician search and filters">
            <div className="ops-filter-panel__search">
              <Search aria-hidden="true" />
              <label className="sr-only" htmlFor="clinician-search">Search clinicians</label>
              <input
                id="clinician-search"
                value={clinicianQuery}
                onChange={(e) => setClinicianQuery(e.target.value)}
                placeholder="Search clinician name, ID, specialization, qualification, or facility"
              />
              {clinicianQuery && (
                <button type="button" onClick={() => setClinicianQuery("")} aria-label="Clear clinician search">
                  <X aria-hidden="true" />
                </button>
              )}
            </div>
            <div className="ops-filter-panel__controls">
              <label>
                Facility
                <select
                  value={clinicianFacilityFilter}
                  onChange={(e) => setClinicianFacilityFilter(e.target.value)}
                >
                  <option value="all">All facilities</option>
                  {clinics.map((c) => (
                    <option key={c.id} value={c.id}>{c.name} ({c.id})</option>
                  ))}
                </select>
              </label>
              <label>
                Specialization
                <select
                  value={specializationFilter}
                  onChange={(e) => setSpecializationFilter(e.target.value)}
                >
                  <option value="all">All specializations</option>
                  {specializations.map((spec) => (
                    <option key={spec} value={spec}>{spec}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="ops-filter-panel__footer">
              <span>
                {loadingDoctors
                  ? "Loading clinicians…"
                  : `${filteredDoctors.length} of ${doctors.length} clinician${doctors.length === 1 ? "" : "s"}`}
              </span>
              {activeClinicianFilters.length > 0 && (
                <button className="ops-clear-filters" type="button" onClick={clearClinicianFilters}>
                  <FilterX aria-hidden="true" /> Clear all
                </button>
              )}
            </div>
            {activeClinicianFilters.length > 0 && (
              <ul className="ops-filter-chips" aria-label="Active clinician filters">
                {activeClinicianFilters.map((f) => (
                  <li key={f.label}>
                    <span>{f.label}</span>
                    <button type="button" onClick={f.clear} aria-label={`Remove ${f.label} filter`}>
                      <X aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {loadingDoctors && (
            <div className="ops-register-loading" aria-busy="true" role="status">
              <span>Loading clinician directory…</span>
              <div className="ops-register-loading__row" />
            </div>
          )}

          {errorDoctors && (
            <section className="ops-error" role="alert" data-testid={TEST_IDS.errorState}>
              <AlertCircle aria-hidden="true" />
              <div>
                <strong>Unable to load clinicians</strong>
                <p>{getErrorMessage(errorDoctors, "Check the server connection and try again.")}</p>
                <button type="button" onClick={() => refetchDoctors()}>
                  <RefreshCw aria-hidden="true" /> Try again
                </button>
              </div>
            </section>
          )}

          {!loadingDoctors && !errorDoctors && filteredDoctors.length === 0 && (
            <section className="ops-register-empty" data-testid={TEST_IDS.emptyState}>
              <UserCheck aria-hidden="true" />
              <h2>No matching clinicians</h2>
              <p>Adjust or clear your search and facility filters to view available clinicians.</p>
              {activeClinicianFilters.length > 0 && (
                <button type="button" onClick={clearClinicianFilters}>Clear filters</button>
              )}
            </section>
          )}

          {!loadingDoctors && !errorDoctors && filteredDoctors.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {filteredDoctors.map((doc) => (
                <article
                  key={doc.id}
                  data-testid={`clinician-card-${doc.id}`}
                  className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-2.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs text-slate-500 bg-slate-100 px-2 py-0.5 rounded">
                        {doc.id}
                      </span>
                      <h2 className="text-base font-bold text-slate-900 mt-1.5">{doc.name}</h2>
                      <p className="text-xs font-semibold text-emerald-800">{doc.specialization}</p>
                    </div>
                  </div>

                  {doc.qualification && (
                    <p className="text-xs text-slate-600">{doc.qualification}</p>
                  )}

                  <div className="space-y-1 text-xs text-slate-600 pt-1">
                    <div className="flex items-center gap-1.5">
                      <Building2 className="h-3.5 w-3.5 text-slate-400 shrink-0" aria-hidden="true" />
                      <span>
                        {doc.clinic_name || doc.clinic_id}
                        {doc.clinic_locality ? ` (${doc.clinic_locality})` : ""}
                      </span>
                    </div>
                    {doc.phone && (
                      <div className="flex items-center gap-1.5">
                        <Phone className="h-3.5 w-3.5 text-slate-400 shrink-0" aria-hidden="true" />
                        <span>{doc.phone}</span>
                      </div>
                    )}
                    {doc.email && (
                      <div className="flex items-center gap-1.5">
                        <Mail className="h-3.5 w-3.5 text-slate-400 shrink-0" aria-hidden="true" />
                        <span>{doc.email}</span>
                      </div>
                    )}
                    {doc.availability && (
                      <div className="flex items-center gap-1.5">
                        <Clock className="h-3.5 w-3.5 text-slate-400 shrink-0" aria-hidden="true" />
                        <span>{doc.availability}</span>
                      </div>
                    )}
                  </div>

                  {canCreate && (
                    <div className="pt-2.5 border-t border-slate-100 flex justify-end">
                      <Link
                        to={`/app/new?clinicId=${encodeURIComponent(doc.clinic_id || "")}&clinicianId=${encodeURIComponent(doc.id)}`}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-[#2F6B4F] hover:underline"
                      >
                        Start referral <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Link>
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
